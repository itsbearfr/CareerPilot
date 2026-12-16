"""Read-only local infrastructure audit. Never starts services or loads Google credentials."""

import hashlib
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
DOCKER = shutil.which("docker") or str(
    Path(os.environ["LOCALAPPDATA"]) / "Programs/DockerDesktop/resources/bin/docker.exe"
)
CONTAINERS = ("careerpilot-postgres-1", "careerpilot-api-1", "careerpilot-n8n-1")
FILES = (
    "backend/app/main.py",
    "backend/app/models.py",
    "backend/app/integrations/google_readonly.py",
    "backend/app/applications/service.py",
    "backend/app/outreach/service.py",
    "backend/migrations/versions/0003_sandbox_communications.py",
    "requirements.lock",
)


def docker(*args):
    result = subprocess.run(
        [DOCKER, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
    )
    if result.returncode:
        # Raw inspect/CLI output may contain credentials or internal execution tokens.
        raise RuntimeError("docker_command_unavailable")
    return result.stdout


def json_payload(output):
    decoder = json.JSONDecoder()
    for i, char in enumerate(output):
        if char == "[":
            try:
                value, _ = decoder.raw_decode(output[i:])
                if isinstance(value, list) and value and isinstance(value[0], dict):
                    return value
            except ValueError:
                pass
    raise ValueError("workflow_export_not_json")


def main():
    os.chdir(ROOT)
    report = {"recorded_at_utc": datetime.now(UTC).isoformat(), "mode": "read_only_preflight"}
    settings = dotenv_values(ROOT / ".env")
    containers = json.loads(docker("inspect", *CONTAINERS))
    report["containers"] = []
    for container in containers:
        env = dict(item.split("=", 1) for item in container["Config"]["Env"] if "=" in item)
        expected = ("DATABASE_URL", "DISCOVERY_API_KEY", "SOURCE_CONFIG", "DRY_RUN", "TIMEZONE")
        if "n8n" in container["Name"]:
            expected = ("N8N_ENCRYPTION_KEY", "GENERIC_TIMEZONE", "N8N_SECURE_COOKIE")
        elif "postgres" in container["Name"]:
            expected = ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
        item = {
            "name": container["Name"].lstrip("/"),
            "image": container["Config"]["Image"],
            "image_id": container["Image"],
            "state": container["State"]["Status"],
            "health": container["State"].get("Health", {}).get("Status"),
            "started_at": container["State"]["StartedAt"],
            "ports": container["NetworkSettings"]["Ports"],
            "required_environment_present": {key: bool(env.get(key)) for key in expected},
            "bind_destinations": [m["Destination"] for m in container["Mounts"]],
        }
        if "api" in container["Name"]:
            item["api_key_matches_host_config"] = env.get("DISCOVERY_API_KEY") == settings.get(
                "DISCOVERY_API_KEY"
            )
            item["dry_run"] = env.get("DRY_RUN") == "true"
        report["containers"].append(item)

    probe = """
import hashlib, json, importlib.metadata
from pathlib import Path
files = FILES
result = {'files': {}, 'packages': {}}
for name in files:
    path = Path('/app') / name
    result['files'][name] = (
        hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    )
packages = ('fastapi','sqlalchemy','alembic','httpx','pydantic','google-auth-oauthlib','keyring')
for package in packages:
    try: result['packages'][package] = importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError: result['packages'][package] = None
print(json.dumps(result))
""".replace("FILES", repr(FILES))
    runtime = json.loads(docker("exec", "careerpilot-api-1", "python", "-c", probe))
    report["runtime_packages"] = runtime["packages"]
    report["code_comparison"] = {
        name: {
            "present_in_container": runtime["files"][name] is not None,
            "matches_workspace": runtime["files"][name]
            == hashlib.sha256((ROOT / name).read_bytes()).hexdigest(),
        }
        for name in FILES
    }
    with httpx.Client(trust_env=False, timeout=10) as client:
        report["api"] = {
            path: client.get("http://127.0.0.1:8000" + path).status_code
            for path in ("/health", "/ready")
        }
        paths = client.get("http://127.0.0.1:8000/openapi.json").json()["paths"]
        report["api"]["route_availability"] = {
            path: path in paths
            for path in (
                "/discovery",
                "/matching/preview",
                "/sandbox/applications",
                "/communications/sandbox/outreach",
            )
        }
        report["api"]["unauthenticated_jobs_status"] = client.get(
            "http://127.0.0.1:8000/jobs"
        ).status_code
        report["api"]["authenticated_jobs_status"] = client.get(
            "http://127.0.0.1:8000/jobs",
            params={"limit": 1},
            headers={"X-API-Key": settings["DISCOVERY_API_KEY"]},
        ).status_code

    url = make_url(settings["DATABASE_URL"])
    if url.host not in {"localhost", "127.0.0.1"}:
        raise ValueError("local_database_required")
    report["databases"] = {}
    for name in ("careerpilot", "careerpilot_test", "careerpilot_sandbox"):
        engine = create_engine(
            url.set(host="127.0.0.1", database=name),
            hide_parameters=True,
            connect_args={"connect_timeout": 5},
        )
        try:
            with engine.connect() as c:
                report["databases"][name] = {
                    "revision": c.scalar(text("SELECT version_num FROM alembic_version")),
                    "job_count": c.scalar(text("SELECT count(*) FROM jobs")),
                    "application_table": bool(c.scalar(text("SELECT to_regclass('applications')"))),
                    "outreach_table": bool(c.scalar(text("SELECT to_regclass('outreach')"))),
                }
        except Exception:
            report["databases"][name] = {"error": "database_audit_unavailable"}
        finally:
            engine.dispose()

    report["workflows"] = []
    for identity in (
        "careerpilotPhase1Discovery",
        "careerpilotPhase4Outreach",
        "careerpilotPhase4Responses",
    ):
        output = docker("exec", "careerpilot-n8n-1", "n8n", "export:workflow", "--id=" + identity)
        workflow = json_payload(output)[0]
        nodes = [n for n in workflow["nodes"] if n["type"] == "n8n-nodes-base.httpRequest"]
        report["workflows"].append(
            {
                "id": identity,
                "active": workflow["active"],
                "has_active_version": bool(workflow.get("activeVersionId")),
                "http_targets": [n["parameters"]["url"] for n in nodes],
                "header_credentials_attached": all(bool(n.get("credentials")) for n in nodes),
            }
        )
    report["temporary_phase4_api_present"] = (
        "careerpilot-phase4-sandbox" in docker("ps", "-a", "--format", "{{.Names}}").splitlines()
    )
    docker("compose", "config", "--quiet")
    report["compose_config_valid"] = True
    output = ROOT / "docs/phase4_5_preflight.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Preflight incomplete: " + type(exc).__name__)
        raise SystemExit(1) from None
