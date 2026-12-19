# ruff: noqa: F401,F811
"""Local-only acceptance cases for the connected workspace."""

from datetime import UTC, datetime, timedelta

import pytest
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

NOW = datetime(2026, 5, 1, 9, tzinfo=UTC)
JOB = dict(
    company="Example",
    title="Backend Intern",
    application_url="https://jobs.example.invalid/jobs/2",
    location="India",
    work_mode="remote",
    description="Backend Python",
    required_skills=["Python"],
)


def test_watch_changes():
    from app.workbench.discovery import Batch, ingest, monitored, watch

    data = {}
    watch(data, "Example", True)
    assert len(data["companies"]) == 1 and monitored(data) == []

    def add(source="greenhouse", **values):
        batch = Batch(source=source, board="lab", jobs=[dict(JOB, **values)])
        ingest(data, batch, NOW)

    add()
    add()
    add("lever")
    assert len(data["notices"]) == 1
    assert len(monitored(data)) == 1
    assert len(monitored(data)[0]["origins"]) == 2
    for name in ("greenhouse", "lever"):
        ingest(data, Batch(source=name, board="lab", status="timeout"), NOW + timedelta(days=1))
    assert monitored(data)[0]["stale"] and not monitored(data)[0]["closed"]
    add(closed=True)
    assert not monitored(data)[0]["closed"]
    add("lever", closed=True)
    assert monitored(data)[0]["closed"]
    add()
    assert data["notices"][-1]["kind"] == "reopened"


@pytest.mark.integration
def test_confirm_import(connected):
    url = ROOT + "/sources"

    def send(**kwargs):
        return connected.post(
            url,
            json={
                "version": connected.get(ROOT).json()["version"],
                "batch": {"source": "manual", "board": "review", "jobs": [JOB]},
                **kwargs,
            },
        )

    preview = send().json()
    assert connected.get(ROOT).json()["total"] == 11
    assert send(confirm="a" * 64).status_code == 409
    assert send(confirm=preview["fingerprint"]).is_success
    assert connected.get(ROOT).json()["total"] == 12
    assert len(connected.get(url).json()["notices"]) == 1
    assert (
        send(
            batch={
                "source": "manual",
                "board": "review",
                "jobs": [dict(JOB, application_url="http://localhost/")],
            }
        ).status_code
        == 422
    )
