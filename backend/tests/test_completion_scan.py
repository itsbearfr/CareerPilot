"""Real PDF decoding with recorded OCR and fail-closed review controls."""

from io import BytesIO
from types import SimpleNamespace

import pytest
from app.workbench import scan
from fastapi import HTTPException
from PIL import Image


def synthetic(width=512, height=400, repeat=False):
    page = Image.new("RGB", (width, height), "white")
    output = BytesIO()
    page.save(output, format="PDF", save_all=repeat, append_images=[page] if repeat else [])
    return output.getvalue()


def test_one_page_only():
    width, height, raw = scan.decode(synthetic())
    assert (width, height, len(raw)) == (512, 400, 512 * 400)
    for data in (b"invalid", synthetic(2401, 100), synthetic(2200, 2200), synthetic(repeat=True)):
        with pytest.raises(ValueError):
            scan.decode(data)


def test_never_infers_or_accepts_a_base():
    initial = dict(
        status="unreadable_or_scanned",
        source="b" * 64,
        pages=[dict(reference="page 1", text="")],
        proposals=[],
        warnings=[],
    )
    result = scan.augment(
        initial, "Student Example\nSkills\nPython, SQL\nData engineering internship"
    )
    assert result["status"] == "unreadable_or_scanned"
    assert len(result["pages"]) == 2 and len(initial["pages"]) == 1
    assert any(row["value"] == "Python" for row in result["proposals"])
    assert all(row["span"] == 1 and row["status"] == "proposed" for row in result["proposals"])
    assert "OCR" in result["pages"][1]["reference"]
    for bad in ("", "   ", "x" * 16001, "invented\x00text"):
        with pytest.raises(ValueError):
            scan.augment(initial, bad)


def test_no_default_authority():
    for personal, allowed in ((False, True), (True, False), (False, False)):
        app = SimpleNamespace(state=SimpleNamespace(personal=personal, scan_enabled=allowed))
        with pytest.raises(HTTPException) as err:
            scan.preview(app, "a" * 64)
        assert err.value.status_code == 404


def test_timeout_is_unavailable(monkeypatch):
    from subprocess import TimeoutExpired

    def hang(*args, **kwargs):
        raise TimeoutExpired("synthetic", 1)

    monkeypatch.setattr(scan.subprocess, "run", hang)
    with pytest.raises(ValueError):
        scan.recognize(b"image")
