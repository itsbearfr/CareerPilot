import importlib.util
import json
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from app.adapters import recovery as r
from app.adapters.base import SourceError
from app.schemas import NormalizedJob


@pytest.mark.parametrize(
    "provider,url",
    [
        ("lever", r.URLS["ashby"][0]),
        ("ashby", r.URLS["lever"][0]),
        ("lever", r.URLS["lever"][0] + "&extra=1"),
        (
            "ashby",
            "https://api.ashbyhq.com/posting-api/job-board/aistudio?includeCompensation=true",
        ),
    ],
)
def test_allowlist_and_budgets_separate(tmp_path, provider, url):
    j = r.Journal(provider, tmp_path / "j.json")
    transport = Mock()
    with pytest.raises(SourceError, match="url_not_approved"):
        j.get(url, transport)
    transport.assert_not_called()


def test_pagination_condition_and_journal_replay(tmp_path):
    j = r.Journal("lever", tmp_path / "j.json")
    j.get(r.URLS["lever"][0], lambda *a: (200, b"[]", {}))
    with pytest.raises(SourceError, match="pagination_condition"):
        j.get(r.URLS["lever"][1], Mock())
    with pytest.raises(FileExistsError):
        r.Journal("lever", j.path)


def test_full_page_condition_and_delay(tmp_path):
    now = [0.0]
    j = r.Journal(
        "lever",
        tmp_path / "j.json",
        clock=lambda: now[0],
        sleep=lambda n: now.__setitem__(0, now[0] + n),
    )
    j.get(r.URLS["lever"][0], lambda *a: (200, json.dumps([{}] * 25).encode(), {}))
    j.get(r.URLS["lever"][1], lambda *a: (200, b"[]", {}))
    assert now[0] == 2
    with pytest.raises(SourceError, match="request_budget"):
        j.get(r.URLS["lever"][0], Mock())


def test_source_failure_does_not_prevent_other_provider(tmp_path):
    lever = Mock(side_effect=SourceError("request_deadline"))
    ashby = Mock(return_value=(200, b'{"jobs":[]}', {"Content-Type": "application/json"}))
    a = r.run_provider("lever", tmp_path / "lever.json", lever)
    b = r.run_provider("ashby", tmp_path / "ashby.json", ashby)
    assert a["status"] == "stopped_no_replay"
    assert b["status"] == "normalized_no_replay" and b["received"] == 0
    assert lever.call_count == ashby.call_count == 1


def test_cli_independent_even_child_timeout():
    spec = importlib.util.spec_from_file_location(
        "recovery_cli", r.ROOT / "scripts/verify_discovery_recovery.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    def executor(p):
        calls.append(p)
        return {"status": "owned_deadline_no_retry" if p == "lever" else "normalized"}

    assert len(module.independent(executor)) == 2
    assert calls == ["lever", "ashby"]


@pytest.mark.parametrize("status", [301, 403, 404, 429, 500])
def test_status_preserved_without_body_or_retry(monkeypatch, status):
    conn = Mock(sock=None, raw=None)
    response = Mock(status=status)
    response.getheader.side_effect = lambda k, default=None: "60" if k == "Retry-After" else default
    conn.getresponse.return_value = response
    # Replace base-class construction while keeping fetch's measured subclass unused.
    monkeypatch.setattr(r, "PinnedHTTPS", Mock(return_value=conn))

    # A callable mock cannot serve as a subclass base: use a tiny synthetic class instead.
    class Base:
        def __new__(cls, *a, **kw):
            return conn

    monkeypatch.setattr(r, "PinnedHTTPS", Base)
    monkeypatch.setattr(r, "public_addresses", lambda *a: ["8.8.8.8"])
    record = {}
    result = r.fetch(r.URLS["ashby"][0], 10, record, lambda: None)
    assert result[0] == status and record["status"] == status and record["retry_after"] == "60"
    assert record["address_family"] == "IPv4"
    response.read1.assert_not_called()
    assert conn.request.call_count == 1


def test_status_partial_bytes_preserved_on_body_failure(monkeypatch):
    conn = Mock(sock=None, raw=None)
    response = Mock(status=200)
    response.getheader.side_effect = lambda k, default=None: {
        "Content-Type": "application/json"
    }.get(k, default)
    response.read1.side_effect = [b'{"jobs":', TimeoutError()]
    conn.getresponse.return_value = response

    class Base:
        def __new__(cls, *a, **kw):
            return conn

    monkeypatch.setattr(r, "PinnedHTTPS", Base)
    monkeypatch.setattr(r, "public_addresses", lambda *a: ["8.8.8.8"])
    record = {}
    with pytest.raises(TimeoutError):
        r.fetch(r.URLS["ashby"][0], 10, record, lambda: None)
    assert record["status"] == 200 and record["bytes"] == 8
    assert record["phase"] == "body" and record["stop_reason"] == "TimeoutError"


def test_manifest_integrity(tmp_path, monkeypatch):
    p = tmp_path / "m.json"
    p.write_text("{}")
    monkeypatch.setattr(r, "MANIFEST", p)
    with pytest.raises(SourceError, match="manifest_changed"):
        r.Journal("lever", tmp_path / "j.json")


def test_captured_matching_keeps_missing_terms_unknown():
    spec = importlib.util.spec_from_file_location(
        "offline_recovery", r.ROOT / "scripts/verify_recovery_offline.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    job = NormalizedJob(
        source="ashby",
        board="synthetic",
        external_id="job1",
        company="Synthetic employer",
        title="Backend Engineer",
        description="Build backend APIs.",
        location="Bengaluru",
        work_mode="on-site",
        application_url="https://jobs.ashbyhq.com/synthetic/job1/application",
        is_fixture=True,
        discovered_at=datetime.now(UTC),
        source_metadata={
            "hosted_url": "https://jobs.ashbyhq.com/synthetic/job1",
            "employment_type": "FullTime",
        },
    )
    listing = module.review_job(job, "a" * 64)
    q = listing.requirements
    assert q.work_mode == "onsite" and q.domain == "Backend"
    assert q.is_internship is None and q.paid is None and q.hours_per_week is None
    assert q.degrees is None and q.graduation_years is None and q.work_country is None
    assert not q.requirements_reviewed
    assert "internship_terms_not_advertised" in q.unresolved_requirements
