import json
from pathlib import Path

import yaml


def test_workflow_is_inactive_and_calls_discovery_without_embedded_secrets():
    workflow = json.loads(Path("workflows/n8n/discovery.json").read_text("utf-8"))
    assert workflow["active"] is False
    http_node = next(n for n in workflow["nodes"] if n["type"] == "n8n-nodes-base.httpRequest")
    assert http_node["parameters"]["url"] == "http://api:8000/discovery"
    assert http_node["parameters"]["genericAuthType"] == "httpHeaderAuth"
    assert "credentials" not in http_node
    assert json.loads(http_node["parameters"]["jsonBody"])["source_id"] == "demo-greenhouse"


def test_compose_exposes_only_loopback_and_requires_migration():
    compose = yaml.safe_load(Path("docker-compose.yml").read_text("utf-8"))
    for service in compose["services"].values():
        assert all(port.startswith("127.0.0.1:") for port in service.get("ports", []))
    assert (
        compose["services"]["api"]["depends_on"]["migrate"]["condition"]
        == "service_completed_successfully"
    )
