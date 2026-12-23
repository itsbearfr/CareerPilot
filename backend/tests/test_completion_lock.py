"""Optional overlay consistency is required even when worker packages are absent."""

import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("workbench_lock", ROOT / "scripts/workbench_lock.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_hashes_and_shared_versions():
    pins = module.pins(module.PINS.read_text())
    lock = module.parse(module.LOCK.read_text())
    shared = module.shared()
    module.validate(pins, lock, shared)
    assert set(pins) & set(shared) >= {"idna", "pyyaml", "urllib3"}
    assert len(lock) == 54
    assert module.parse(module.canonical(lock)) == lock
    for key in ["idna", "pyyaml", "urllib3"]:
        bad = dict(lock)
        bad[key] = (lock[key][0], {"sha256:" + "0" * 64})
        with pytest.raises(ValueError):
            module.validate(pins, bad, shared)
    with pytest.raises(ValueError):
        module.validate(dict(pins, celery="0"), lock, shared)


@pytest.mark.parametrize(
    "data",
    [
        "bad==1",
        "bad==1 --hash=sha256:abc",
        "bad==2 --index-url=https://example.invalid",
        "bad==2 --hash=sha256:" + "f" * 64 + "\nbad==1",
    ],
)
def test_nonreproducible_lock(data):
    with pytest.raises(ValueError):
        module.parse(data)


def test_worker_build_and_isolation():
    docker = (ROOT / "Dockerfile.workbench").read_text()
    assert " --no-deps" not in docker and " --require-hashes" in docker
    assert "-r requirements.lock -r requirements-workbench.lock" in docker
    assert (ROOT / "Dockerfile.workbench.dockerignore").read_text().splitlines() == [
        "**",
        "!requirements.lock",
        "!requirements-workbench.lock",
        "!backend/app/**/*.py",
    ]
    compose = yaml.safe_load((ROOT / "compose.workbench.yml").read_text())
    assert compose["networks"]["inventory"]["internal"] is True
    services = compose["services"]
    for item in services.values():
        assert item["pull_policy"] == "never"
        assert not any(k in item for k in ("ports", "volumes", "privileged", "network_mode"))
        assert item["networks"] == ["inventory"]
    worker = services["inventory-worker"]
    assert services["inventory-broker"]["healthcheck"]["test"] == ["CMD", "redis-cli", "ping"]
    assert worker["depends_on"]["inventory-broker"]["condition"] == "service_healthy"
    assert "TEST_DATABASE_URL" not in worker["environment"]
    assert worker["environment"]["CAREERPILOT_WORKER_URL_FILE"] == "/run/secrets/worker_database"


def test_inventory_secret_is_exclusive(monkeypatch, tmp_path):
    from app.workbench import local_worker as worker

    monkeypatch.setenv("CAREERPILOT_WORKER_URL_FILE", "/run/secrets/worker_database")
    monkeypatch.setenv("TEST_DATABASE_URL", "unrelated")
    with pytest.raises(ValueError, match="one_worker_secret_required"):
        worker.database_url()
    monkeypatch.delenv("TEST_DATABASE_URL")
    file = tmp_path / "worker_database"
    monkeypatch.setattr(worker, "Path", lambda _: file)
    url = "postgresql+psycopg://phase0_test@inventory-db:5432/careerpilot_test"
    file.write_text(url)
    assert worker.database_url().host == "inventory-db"
    for bad in [
        "sensitive@example.invalid",
        url.replace("inventory-db", "127.0.0.1"),
        url + "?x=sensitive",
        url.replace("careerpilot_test", "other"),
        "x" * 2049,
    ]:
        file.write_text(bad)
        with pytest.raises(ValueError) as error:
            worker.database_url()
        assert "sensitive" not in str(error.value)
    monkeypatch.setenv("CAREERPILOT_WORKER_URL_FILE", "other")
    with pytest.raises(ValueError):
        worker.database_url()
