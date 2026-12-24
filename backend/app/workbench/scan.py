"""Explicit private review of one scanned page. Recognition never approves a base."""

import io
import os
import struct
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import HTTPException
from pydantic import Field

from app.assistant.documents import MAX_UPLOAD
from app.profiles.documents import proposals
from app.profiles.store import Conflict
from app.repositories.planning import state
from app.workbench.common import Strict, history
from app.workbench.library import original, sources

ROOT = Path(__file__).resolve().parents[3]
_slot = BoundedSemaphore(1)
HELPER = ROOT / "scripts/recognize_scan.ps1"


class Request(Strict):
    source: str = Field(pattern="^[a-f0-9]{64}$")


def allowed(app):
    return bool(
        getattr(app.state, "personal", False) is True
        and getattr(app.state, "scan_enabled", False) is True
        and sys.platform == "win32"
        and HELPER.is_file()
    )


def pixels(w, h):
    return 32 <= w <= 2400 and 32 <= h <= 2400 and w * h <= 4_000_000


def decode(raw):
    """Accept one full-page JPEG only, without annotations, masks or overlays."""
    from PIL import Image
    from pypdf import PdfReader, apply_configuration

    try:
        if not raw.startswith(b"%PDF-") or len(raw) > MAX_UPLOAD:
            raise ValueError
        with apply_configuration(
            zlib_maximum_output_length=8_000_000, maximum_declared_stream_length=8_000_000
        ):
            reader = PdfReader(io.BytesIO(raw), strict=True)
            if reader.is_encrypted or len(reader.pages) != 1:
                raise ValueError
            page = reader.pages[0]
            if page.rotation or page.get("/Annots") or list(page.cropbox) != list(page.mediabox):
                raise ValueError
            ops = page.get_contents().operations
            if [op for _, op in ops] != [b"q", b"cm", b"Do", b"Q"]:
                raise ValueError
            x0, y0, x1, y1 = page.mediabox
            if not (x1 > x0 and y1 > y0) or list(ops[1][0]) != [x1 - x0, 0, 0, y1 - y0, x0, y0]:
                raise ValueError
            (name,) = ops[2][0]
            obj = page["/Resources"]["/XObject"][name]
            if (
                obj["/Subtype"] != "/Image"
                or obj["/Filter"] != "/DCTDecode"
                or obj["/BitsPerComponent"] != 8
                or obj["/ColorSpace"] not in ["/DeviceGray", "/DeviceRGB"]
                or any(k in obj for k in ["/Decode", "/SMask", "/ImageMask", "/Mask", "/OC", "/F"])
            ):
                raise ValueError
            with Image.open(io.BytesIO(obj.get_data()), formats=["JPEG"]) as image:
                w, h = image.size
                if not pixels(w, h) or (w, h) != (obj["/Width"], obj["/Height"]):
                    raise ValueError
                return w, h, image.convert("L").tobytes()
    except Exception:
        raise ValueError("unsupported_scan") from None


def recognize(raw):
    def run(cmd, data, timeout):
        try:
            result = subprocess.run(
                cmd,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=ROOT / "backend",
                timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ValueError("scan_unavailable") from None
        if result.returncode:
            raise ValueError("scan_unavailable")
        return result.stdout

    data = run([sys.executable, "-m", "app.workbench.scan_worker"], raw, 12)
    if len(data) < 8:
        raise ValueError("scan_unavailable")
    w, h = struct.unpack(">II", data[:8])
    if not pixels(w, h) or len(data) != 8 + w * h:
        raise ValueError("scan_unavailable")
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = run(
        [str(ps), "-NoLogo", "-NonInteractive", "-NoProfile", "-File", str(HELPER), str(w), str(h)],
        data[8:],
        15,
    )
    return result.decode("utf8").strip()


def augment(src, text):
    if not text.strip() or len(text) > 16000 or "\x00" in text:
        raise ValueError("no_text")
    result = deepcopy(src)
    page = dict(reference="OCR page 1 (English, unverified)", text=text)
    index = len(result["pages"])
    result["pages"].append(page)
    result["proposals"] = [
        dict(kind=f.kind, value=f.value, span=index, status="proposed")
        for f in proposals(dict(pages=[page]), src["source"], [])
        if f.quote and f.quote in text
    ]
    result["ocr"] = "windows-en-US"
    result["warnings"].append("OCR may misread letters or numbers. Check every value.")
    return result


def preview(app, key):
    if not allowed(app):
        raise HTTPException(404, "scan_disabled")
    source = sources(history(app)).get(key)
    if not source or source["suffix"] != ".pdf" or source["status"] != "unreadable_or_scanned":
        raise Conflict("scan_source_required")
    ws = app.state.assistant
    raw = original(ws, key, source)
    if source.get("ocr"):
        return source
    if any(page["text"].strip() for page in source["pages"]):
        raise HTTPException(422, "manual_review_required")
    if not _slot.acquire(blocking=False):
        raise HTTPException(409, "scan_in_progress")
    try:
        result = augment(source, recognize(raw))
    except ValueError:
        raise HTTPException(422, "scan_unavailable_enter_manually") from None
    finally:
        _slot.release()
    if not allowed(app):
        raise HTTPException(404, "scan_disabled")
    with app.state.sessions.begin() as s:
        row = state(s)
        data = deepcopy(row.data)
        current = sources(data).get(key)
        if current != source:
            raise Conflict("source_changed")
        original(ws, key, current)
        sources(data)[key] = result
        row.data = data
        row.version += 1
    return result
