"""One fresh portal snapshot per projection, never a persisted decision."""

import json
from pathlib import Path

import pytest
from app.browser.routing import for_job, route_snapshot
from app.opportunities.projections import project_catalog

JOB = json.loads((Path(__file__).parent / "fixtures/v2_baseline.json").read_text("utf-8"))[
    "catalog"
][0]


def test_snapshot_first_match_mutation_and_refresh(monkeypatch):
    reads = []

    def read(path, encoding):
        assert path.name == "portal-routes.json"
        reads.append(path)
        row = {
            "url": JOB["application_url"],
            "eligibility_conflicts": ["late"] if len(reads) == 1 else [],
        }
        return json.dumps([row, {**row, "eligibility_conflicts": ["duplicate"]}])

    monkeypatch.setattr(Path, "read_text", read)
    assert project_catalog([]) == []
    first, second = project_catalog([JOB, JOB])
    assert len(reads) == 1
    assert first["eligibility"] == "ineligible"
    first["portal_route"]["eligibility_conflicts"].clear()
    assert second["portal_route"]["eligibility_conflicts"] == ["late"]
    assert project_catalog([JOB])[0]["portal_route"]["eligibility_conflicts"] == []
    assert len(reads) == 2


def test_snapshot_reset_on_nested_failure_and_no_stale_fallback(monkeypatch):
    versions = iter(["outer", "inner", "current"])
    monkeypatch.setattr(
        Path,
        "read_text",
        lambda *args: json.dumps([{"url": JOB["application_url"], "version": next(versions)}]),
    )
    with route_snapshot():
        with pytest.raises(ValueError), route_snapshot():
            assert for_job(JOB)["version"] == "inner"
            raise ValueError
        assert for_job(JOB)["version"] == "outer"
    assert for_job(JOB)["version"] == "current"
    monkeypatch.setattr(Path, "read_text", lambda *args: "{")
    with pytest.raises(json.JSONDecodeError):
        project_catalog([JOB])
