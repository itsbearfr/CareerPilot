"""No Node or prebuilt UI required by the existing Python suite."""
# ruff: noqa: F401,F811

import pytest
from app.dashboard import aurora
from app.dashboard.api import create_dashboard
from fastapi.testclient import TestClient
from test_application_postgres import db
from test_browser_worker import browser_db

ORIGIN = "http://127.0.0.1:8011"
TOKEN = "local-aurora-test-" + "x" * 40


@pytest.mark.integration
def test_local_aurora_shares_auth_and_is_opt_in(browser_db, tmp_path, monkeypatch):
    engine = browser_db.kw["bind"]
    monkeypatch.setattr(aurora, "BUILD", tmp_path)
    legacy = create_dashboard(engine, TOKEN)
    with TestClient(legacy, base_url=ORIGIN) as http:
        assert http.get("/v2/").status_code == 404
        original = http.get("/").content
    with pytest.raises(ValueError, match="build_aurora"):
        create_dashboard(engine, TOKEN, aurora_enabled=True)

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("Synthetic dashboard")
    (tmp_path / "assets/app.js").write_text("void 0")
    (tmp_path / "private.txt").write_text("excluded")
    app = create_dashboard(engine, TOKEN, aurora_enabled=True)
    with TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}) as http:
        assert http.get("/").content == original
        for path in ("/v2", "/v2/", "/v2/assets/app.js"):
            assert http.get(path, headers={"x-campaign-key": TOKEN}).status_code == 401
        assert http.post("/login", json={"token": TOKEN}).status_code == 200
        page = http.get("/v2/")
        assert page.text == "Synthetic dashboard"
        assert page.headers["cache-control"] == "no-store"
        assert (
            page.headers["content-security-policy"]
            == http.get("/").headers["content-security-policy"]
        )
        assert http.get("/v2/assets/app.js").text == "void 0"
        assert http.get("/v2/private.txt").status_code == 404
        assert http.get("/v2/assets/%2e%2e/private.txt").status_code == 404
        assert http.get("/v2", headers={"host": "localhost:8011"}).status_code == 403
        assert http.post("/v2", headers={"origin": "null"}).status_code == 403
        assert http.get("/api/product").status_code == 200
        monkeypatch.setattr(
            "app.dashboard.api.time", type("Clock", (), {"monotonic": lambda: 1e20})
        )
        assert http.get("/v2").status_code == 401
        assert http.get("/v2/assets/app.js").status_code == 401


def test_aurora_never_mounts_on_an_execution_host():
    for options in ({"production_review": True}, {"campaign_factory": object()}):
        with pytest.raises(ValueError, match="aurora_requires_local_simulation"):
            create_dashboard(None, TOKEN, aurora_enabled=True, **options)
