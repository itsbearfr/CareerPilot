from unittest.mock import MagicMock

import pytest
from app.core.config import Settings, SourceConfig, SourceFile
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError


def test_health_and_auth_without_database(settings):
    engine = MagicMock()
    with TestClient(create_app(settings, engine=engine)) as client:
        response = client.get("/health")
        assert response.json() == {"status": "ok", "dry_run": True}
        assert response.headers["X-Request-ID"]
        assert client.get("/jobs").status_code == 401
        assert client.post("/discovery", json={"source_id": "demo"}).status_code == 401
        headers = {"X-API-Key": settings.discovery_api_key.get_secret_value()}
        assert client.get("/sources", headers=headers).json()[0]["mode"] == "fixture"
        assert (
            client.post("/discovery", json={"source_id": "bad"}, headers=headers).status_code == 404
        )
        assert (
            client.post(
                "/discovery", json={"source_id": "demo", "url": "http://evil"}, headers=headers
            ).status_code
            == 422
        )
        assert client.get("/jobs?limit=201", headers=headers).status_code == 422
    engine.connect.assert_not_called()


def test_readiness_redacts_database_errors(settings):
    engine = MagicMock()
    engine.connect.side_effect = OperationalError("sensitive SQL", {}, Exception("password"))
    with TestClient(create_app(settings, engine=engine)) as client:
        response = client.get("/ready")
        assert response.status_code == 503
        assert response.json() == {"detail": "Database unavailable"}


def test_source_cannot_escape_fixed_host():
    with pytest.raises(ValidationError):
        SourceConfig(id="test", adapter="greenhouse", board="../../evil", company="test")


def test_duplicate_source_ids_rejected(source):
    with pytest.raises(ValidationError):
        SourceFile(sources=[source, source])


def test_live_side_effect_mode_rejected(settings):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url=settings.database_url,
            discovery_api_key=settings.discovery_api_key,
            dry_run=False,
        )


def test_settings_load_dry_run_from_environment(monkeypatch, settings):
    monkeypatch.setenv("DRY_RUN", "true")
    loaded = Settings(
        _env_file=None,
        database_url=settings.database_url,
        discovery_api_key=settings.discovery_api_key,
    )
    assert loaded.dry_run is True
    monkeypatch.setenv("DRY_RUN", "false")
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url=settings.database_url,
            discovery_api_key=settings.discovery_api_key,
        )
