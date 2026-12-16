from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace

from app.dashboard import discovery


def test_unchanged_freshness_does_not_reconsume_evaluation_capacity(monkeypatch):
    raw = {
        "application_url": "https://employer.invalid/job",
        "description": "Python intern",
        "discovered_at": "2026-12-09T12:00:00Z",
        "source_metadata": {"observed_at": "old"},
    }
    later = deepcopy(raw)
    later["discovered_at"] = "2026-12-09T13:00:00Z"
    later["source_metadata"]["observed_at"] = "new"
    assert discovery.evaluation_key(raw, {}) == discovery.evaluation_key(later, {})
    monkeypatch.setattr(
        discovery, "completed", lambda *args: (_ for _ in ()).throw(AssertionError("No new budget"))
    )
    row = {
        "application_url": raw["application_url"],
        "matching": [],
        "evaluation_cache_key": discovery.evaluation_key(raw, {}),
    }
    report = {"results": [{"jobs": [later]}]}
    result = discovery.project_batch(None, report, {}, [row])
    assert result[0]["observed_at"] == later["discovered_at"]
    assert report["results"][0]["evaluations_reused"] == 2
    assert discovery.evaluation_key(raw, {"changed": True}) != discovery.evaluation_key(raw, {})
    assert discovery.evaluation_key(
        {**raw, "description": "Different requirement"}, {}
    ) != discovery.evaluation_key(raw, {})


def test_independent_sources_are_interleaved(monkeypatch):
    calls = []
    monkeypatch.setattr(discovery, "completed", lambda *args: None)
    monkeypatch.setattr(discovery.NormalizedJob, "model_validate", lambda row: row)
    monkeypatch.setattr(discovery, "project", lambda row, profile: calls.append(row["id"]) or row)
    report = {"results": [{"jobs": [{"id": "a1"}, {"id": "a2"}]}, {"jobs": [{"id": "b1"}]}]}
    discovery.project_batch(SimpleNamespace(begin_nested=nullcontext), report, {})
    assert calls == ["a1", "b1", "a2"]
