"""Optional local Vue mount. Only serve the entry point and Vite's asset directory."""

from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

BUILD = Path(__file__).resolve().parents[3] / "frontend" / "dist"


def install(app, *, connected=False):
    entry = BUILD / "index.html"
    assets = BUILD / "assets"
    if (
        not entry.is_file()
        or not assets.is_dir()
        or entry.resolve().parent != BUILD
        or assets.resolve().parent != BUILD
    ):
        raise ValueError("build_aurora_frontend_first")

    if connected:
        from app.dashboard.aurora_data import install as install_data

        html = entry.read_text(encoding="utf-8")
        marker = 'data-aurora="demo"'
        if html.count(marker) != 1:
            raise ValueError("rebuild_aurora_for_connected_mode")
        html = html.replace(marker, 'data-aurora="connected"')
        if hasattr(getattr(app.state, "accounts", None), "issuer"):
            html = html.replace(
                'data-aurora="connected"', 'data-aurora="connected" data-student="yes"'
            )
        if getattr(app.state, "personal", False):
            html = html.replace(
                'data-aurora="connected"', 'data-aurora="connected" data-personal="yes"'
            )
        install_data(app)

    @app.get("/v2")
    @app.get("/v2/")
    def aurora(request: Request):
        if not connected:
            return FileResponse(entry)
        stamp = getattr(request.state, "workspace_stamp", None)
        if stamp:
            return HTMLResponse(
                html.replace(
                    'data-aurora="connected"', f'data-aurora="connected" data-scope="{stamp}"'
                )
            )
        return HTMLResponse(html)

    @app.get("/api/v2/session")
    def check_session():
        return {"active": True}

    app.mount("/v2/assets", StaticFiles(directory=assets), name="aurora_assets")
