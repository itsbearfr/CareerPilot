"""No network: standing authorization budgets, access policy and provider independence."""

import httpx
import pytest
from app.adapters.base import SourceError
from app.adapters.standing import PublicRun, urls_for
from app.core.config import SourceConfig


def source(board="example", adapter="lever"):
    return SourceConfig(
        id="fixture-" + board,
        adapter=adapter,
        board=board,
        company="Synthetic Employer",
        mode="live",
        live_enabled=True,
        max_requests=1,
        provenance="Synthetic transport fixture",
        min_interval_seconds=3,
    )


def test_policy_rate_query_and_failed_company_isolation(tmp_path):
    a, b = source("first"), source("second")
    calls, sleeps = [], []

    def fetch(url, timeout):
        calls.append(url)
        if url.endswith("robots.txt"):
            return b"User-agent: *\nAllow: /\nCrawl-delay: 4", "text/plain"
        if "/first?" in url:
            raise TimeoutError()
        return b"[]", "application/json"

    run = PublicRun(tmp_path, [a, b], fetch=fetch, clock=lambda: 0, sleep=sleeps.append)
    with pytest.raises(SourceError):
        run.handle(httpx.Request("GET", urls_for(a)[0]))
    assert run.handle(httpx.Request("GET", urls_for(b)[0])).json() == []
    assert len(calls) == 3 and sleeps[-1] >= 4
    assert "mode=json&skip=0&limit=100" in calls[-1]
    with pytest.raises(SourceError):
        run.handle(httpx.Request("POST", urls_for(b)[0]))
    assert len(calls) == 3


def test_denied_policy_never_requests_jobs_and_exact_allowlist(tmp_path):
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        return b"User-agent: *\nDisallow: /", "text/plain"

    s = source()
    run = PublicRun(tmp_path, [s], fetch=fetch, sleep=lambda _: None)
    with pytest.raises(SourceError, match="robots_disallowed"):
        run.handle(httpx.Request("GET", urls_for(s)[0]))
    with pytest.raises(SourceError):
        run.handle(httpx.Request("GET", "https://unapproved.invalid/"))
    assert len(calls) == 1


def test_request_intent_persisted_and_budget_not_overspent(tmp_path):
    import json

    s = source()
    run = PublicRun(
        tmp_path,
        [s],
        fetch=lambda *_: (b"[]", "application/json"),
        clock=lambda: 0,
        sleep=lambda _: None,
    )
    for _ in range(20):
        run.get(urls_for(s)[0])
    with pytest.raises(SourceError, match="budget"):
        run.get(urls_for(s)[0])
    saved = json.loads(run.path.read_text())
    assert len(saved["requests"]) == 20 and all(r["status"] == 200 for r in saved["requests"])


def test_policy_denial_survives_a_new_run(tmp_path):
    s = source()
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        return b"User-agent: *\nDisallow: /", "text/plain"

    first = PublicRun(tmp_path, [s], fetch=fetch, sleep=lambda _: None)
    with pytest.raises(SourceError):
        first.handle(httpx.Request("GET", urls_for(s)[0]))
    second = PublicRun(tmp_path, [s], fetch=fetch, sleep=lambda _: None)
    with pytest.raises(SourceError):
        second.handle(httpx.Request("GET", urls_for(s)[0]))
    assert len(calls) == 1


def test_projection_preserves_graduation_conflict_and_unknowns():
    import json
    from datetime import UTC, datetime
    from pathlib import Path

    from app.dashboard.discovery import project
    from app.schemas import NormalizedJob

    candidate = json.loads(Path("evaluation/phase2_cases.json").read_text())["base_request"][
        "candidate"
    ]
    job = NormalizedJob(
        source="lever",
        board="fixture",
        external_id="qa",
        company="Synthetic",
        title="QA Engineering Intern",
        description="Must-have: Bachelor's degree; passing out date between 2023 - 2025.",
        location="India",
        application_url="https://jobs.lever.co/fixture/qa/apply",
        discovered_at=datetime.now(UTC),
        is_fixture=True,
    )
    result = project(job, {"candidate": candidate})
    assert all(
        "graduation_year_mismatch" in m["categories"]["explicit_hard_failures"]
        for m in result["matching"]
    )
    assert result["stipend"] == "unknown"


def test_larger_batch_retains_evaluations_at_capacity(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from app.applications.domain import ApplicationError
    from app.dashboard import discovery

    calls = []

    def spend(*args):
        if len(calls) == 2:
            raise ApplicationError("campaign_budget_exhausted")
        calls.append(args)

    monkeypatch.setattr(discovery, "completed", spend)
    monkeypatch.setattr(discovery.NormalizedJob, "model_validate", lambda row: row)
    monkeypatch.setattr(discovery, "project", lambda row, profile: row)
    report = {"results": [{"jobs": [{"id": "one"}, {"id": "two"}]}]}
    rows = discovery.project_batch(SimpleNamespace(begin_nested=nullcontext), report, {})
    assert rows == [{"id": "one"}] and len(calls) == 2
    assert report["results"][0]["evaluation_gaps"] == ["ApplicationError"]
