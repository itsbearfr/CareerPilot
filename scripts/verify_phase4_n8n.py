"""Run inactive Phase 4 workflows using a NEW temporary API container.

Requires Docker access. Never starts/restarts existing services. Reads only local
service configuration, not Google credentials. Raw n8n execution output stays private.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import dotenv_values  # noqa: E402
from phase3 import database  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

DOCKER = shutil.which("docker") or str(
    Path(os.environ["LOCALAPPDATA"]) / "Programs/DockerDesktop/resources/bin/docker.exe"
)
NAME = "careerpilot-phase4-sandbox"
PRIVATE = ROOT / "private/phase4-runtime"


def docker(*args):
    result = subprocess.run(
        [DOCKER, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=100,
    )
    if result.returncode:
        (PRIVATE / "last-docker-error.log").write_text(
            result.stdout + result.stderr, encoding="utf-8"
        )
        raise RuntimeError("Local Docker/n8n command failed; private diagnostic saved")
    return result.stdout


def parse_json(output):
    # n8n may prepend runner warnings even with --rawOutput.
    decoder = json.JSONDecoder()
    for i, ch in enumerate(output):
        if ch in "{[":
            try:
                value, _ = decoder.raw_decode(output[i:])
                if isinstance(value, dict) and "data" in value:
                    return value
            except ValueError:
                pass
    raise RuntimeError("Execution JSON unavailable; inspect private runtime output")


def main():
    os.chdir(ROOT)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    before = json.loads(
        docker("inspect", "careerpilot-api-1", "careerpilot-postgres-1", "careerpilot-n8n-1")
    )
    before = {r["Name"]: r["State"]["StartedAt"] for r in before}
    names = docker("ps", "-a", "--format", "{{.Names}}").splitlines()
    if NAME in names:
        raise RuntimeError("Temporary container already exists; inspect it before retrying")
    engine = database("careerpilot_sandbox")
    engine.dispose()
    settings = dotenv_values(ROOT / ".env")
    url = make_url(settings["DATABASE_URL"]).set(host="postgres", database="careerpilot_sandbox")
    envfile = PRIVATE / "sandbox.env"
    envfile.write_text(
        "DATABASE_URL="
        + url.render_as_string(hide_password=False)
        + "\nDISCOVERY_API_KEY="
        + settings["DISCOVERY_API_KEY"]
        + "\nSOURCE_CONFIG=config/sources.json\nDRY_RUN=true\n",
        encoding="utf-8",
    )
    started = False
    try:
        docker(
            "run",
            "-d",
            "--name",
            NAME,
            "--network",
            "careerpilot_default",
            "--env-file",
            str(envfile),
            "--mount",
            f"type=bind,source={ROOT / 'backend'},target=/app/backend,readonly",
            "--mount",
            f"type=bind,source={ROOT / 'config'},target=/app/config,readonly",
            "careerpilot-api",
        )
        started = True
        envfile.unlink()
        ready = False
        for _ in range(20):
            result = subprocess.run(
                [
                    DOCKER,
                    "exec",
                    NAME,
                    "python",
                    "-c",
                    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready',timeout=2)",
                ],
                capture_output=True,
                timeout=5,
            )
            if result.returncode == 0:
                ready = True
                break
            time.sleep(1)
        if not ready:
            (PRIVATE / "sandbox-api.log").write_text(docker("logs", NAME), encoding="utf-8")
            raise RuntimeError("New sandbox API did not become ready")
        docker(
            "exec",
            "careerpilot-n8n-1",
            "n8n",
            "export:workflow",
            "--id=careerpilotPhase1Discovery",
            "--output=/tmp/phase4-baseline.json",
        )
        docker("cp", "careerpilot-n8n-1:/tmp/phase4-baseline.json", str(PRIVATE / "baseline.json"))
        baseline = json.loads((PRIVATE / "baseline.json").read_text(encoding="utf-8"))[0]
        credential = next(n["credentials"] for n in baseline["nodes"] if n.get("credentials"))
        reports = []
        for file, workflow_id in [
            ("outreach_sandbox.json", "careerpilotPhase4Outreach"),
            ("responses_sandbox.json", "careerpilotPhase4Responses"),
        ]:
            workflow = json.loads((ROOT / "workflows/n8n" / file).read_text())
            workflow["id"] = workflow_id
            for node in workflow["nodes"]:
                if node["type"] == "n8n-nodes-base.httpRequest":
                    node["credentials"] = credential
            local = PRIVATE / file
            local.write_text(json.dumps(workflow), encoding="utf-8")
            docker("cp", str(local), "careerpilot-n8n-1:/tmp/" + file)
            docker("exec", "careerpilot-n8n-1", "n8n", "import:workflow", "--input=/tmp/" + file)
            raw = docker(
                "exec",
                "-e",
                "N8N_RUNNERS_BROKER_PORT=5680",
                "careerpilot-n8n-1",
                "n8n",
                "execute",
                "--id=" + workflow_id,
                "--rawOutput",
            )
            (PRIVATE / (workflow_id + ".log")).write_text(raw, encoding="utf-8")
            execution = parse_json(raw)
            result = execution["data"]["resultData"]
            if result.get("error"):
                raise RuntimeError("Sandbox workflow execution failed")
            nodes = {}
            for node, runs in result["runData"].items():
                last = runs[-1]
                nodes[node] = {
                    "status": last.get("executionStatus"),
                    "duration_ms": last.get("executionTime"),
                    "result": last.get("data", {}).get("main", [[]])[0],
                }
            docker(
                "exec",
                "careerpilot-n8n-1",
                "n8n",
                "export:workflow",
                "--id=" + workflow_id,
                "--output=/tmp/phase4-check.json",
            )
            docker("cp", "careerpilot-n8n-1:/tmp/phase4-check.json", str(PRIVATE / "check.json"))
            exported = json.loads((PRIVATE / "check.json").read_text(encoding="utf-8"))[0]
            assert exported["active"] is False and not exported.get("activeVersionId")
            reports.append(
                {
                    "workflow": workflow_id,
                    "status": execution.get("status"),
                    "nodes": nodes,
                    "active": False,
                    "activeVersionId": exported.get("activeVersionId"),
                }
            )
        after = json.loads(
            docker("inspect", "careerpilot-api-1", "careerpilot-postgres-1", "careerpilot-n8n-1")
        )
        after = {r["Name"]: r["State"]["StartedAt"] for r in after}
        assert after == before
        report = {
            "mode": "sandbox",
            "n8n_version": "2.49.8",
            "existing_services_restarted": False,
            "api": "temporary container; installed image with current backend mounted read-only",
            "database": "careerpilot_sandbox",
            "workflows": reports,
        }
        (ROOT / "docs/phase4_n8n_verification.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        print(
            json.dumps(
                {
                    "workflows": [r["workflow"] for r in reports],
                    "status": "success",
                    "active": False,
                    "existing_services_restarted": False,
                }
            )
        )
    finally:
        if envfile.exists():
            envfile.unlink()
        if started:
            docker("rm", "-f", NAME)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Sandbox workflow verification failed: " + str(exc), file=sys.stderr)
        sys.exit(1)
