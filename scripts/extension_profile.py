"""One temporary full Chromium profile for the optional reviewed listing handoff."""

import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from benchmark_ingestion import ROOT

FILES = ("manifest.json", "logic.mjs", "capture.html", "popup.mjs", "transfer.mjs")


def require(value):
    if not value:
        raise ValueError("invalid_extension_package")


@contextmanager
def isolated_extension(pw, private, *, headless):
    require(private.resolve() == private and private == ROOT / "private")
    with TemporaryDirectory(prefix="ext-check-", dir=private) as name:
        folder = Path(name)
        require(folder.resolve() == folder and folder.parent == private and "," not in name)
        package = folder / "unpacked"
        package.mkdir()
        with ZipFile(folder / "selection.zip", "x") as z:
            for key in FILES:
                f = ROOT / "extension" / key
                require(f.is_file() and f.resolve() == f)
                z.write(f, key)
            require(z.testzip() is None)
            for key in FILES:
                (package / key).write_bytes(z.read(key))
        manifest = json.loads((package / "manifest.json").read_text("utf8"))
        require(manifest["permissions"] == ["activeTab", "scripting"])
        require(
            not any(
                k in manifest
                for k in ("host_permissions", "content_scripts", "optional_permissions")
            )
        )
        require(manifest["externally_connectable"] == {"matches": ["http://127.0.0.1/*"]})
        require("connect-src 'none'" in manifest["content_security_policy"]["extension_pages"])
        binary = Path(pw.chromium.executable_path)
        if not binary.is_file():
            binary = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        if not binary.is_file():
            raise RuntimeError("Full local Chromium or Edge required for MV3")
        ctx = pw.chromium.launch_persistent_context(
            str(folder / "browser"),
            headless=headless,
            executable_path=str(binary),
            args=[
                "--disable-background-networking",
                "--disable-sync",
                "--no-first-run",
                "--disable-component-update",
                "--disable-default-apps",
                "--disable-breakpad",
                "--metrics-recording-only",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                f"--disable-extensions-except={package}",
                f"--load-extension={package}",
            ],
        )
        try:
            worker = (
                ctx.service_workers[0]
                if ctx.service_workers
                else ctx.wait_for_event("serviceworker", timeout=10000)
            )
            require(
                worker.url.startswith("chrome-extension://")
                and worker.url.endswith("/transfer.mjs")
            )
            yield ctx, worker.url.removesuffix("transfer.mjs")
        finally:
            ctx.close()
