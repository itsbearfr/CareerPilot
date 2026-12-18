"""Optional built Vue demo. Only serve the entry point and Vite's asset directory."""

from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BUILD = Path(__file__).resolve().parents[3] / "frontend" / "dist"


def install(app):
    entry = BUILD / "index.html"
    assets = BUILD / "assets"
    if (
        not entry.is_file()
        or not assets.is_dir()
        or entry.resolve().parent != BUILD
        or assets.resolve().parent != BUILD
    ):
        raise ValueError("build_aurora_frontend_first")

    @app.get("/v2")
    @app.get("/v2/")
    def aurora():
        return FileResponse(entry)

    app.mount("/v2/assets", StaticFiles(directory=assets), name="aurora_assets")
