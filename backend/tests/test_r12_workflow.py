from pathlib import Path

import yaml


def test_local_workflow_has_no_service_credentials_or_publication():
    root = Path(__file__).resolve().parents[2]
    raw = (root / ".github/workflows/offline-regression.yml").read_text("utf8")
    obj = yaml.load(raw, Loader=yaml.BaseLoader)
    assert obj["on"] == "workflow_dispatch" and obj["permissions"] == {"contents": "read"}
    job = obj["jobs"]["regression"]
    assert "services" not in job and "secrets." not in raw
    assert job["steps"][0]["with"]["persist-credentials"] == "false"
    runs = [step["run"] for step in job["steps"] if "run" in step]
    assert "uv sync --frozen" in runs[0] and "npm ci" in runs[0]
    assert runs[1].endswith("scripts/offline_quality.py --full")
    assert runs[2].endswith("scripts/build_release_candidate.py --audit-only")
    assert "n8n" not in raw and "deploy" not in raw.lower()
