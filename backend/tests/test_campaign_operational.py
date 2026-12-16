# ruff: noqa: F811
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from app.applications.domain import ApplicationError
from app.campaigns import contact_clearance, operational
from test_browser_worker import browser_db, db  # noqa: F401


@pytest.mark.parametrize(
    "payload,allowed",
    [
        ({}, True),
        ({"messages": [{"id": "x"}]}, False),
        ({"nextPageToken": "more"}, False),
        ({"resultSizeEstimate": 1}, False),
    ],
)
def test_narrow_company_clearance(monkeypatch, payload, allowed):
    calls = []
    monkeypatch.setattr(
        contact_clearance, "load_capability", lambda *a: SimpleNamespace(token="synthetic")
    )

    def reply(request):
        calls.append(request)
        assert request.method == "GET" and request.url.path.endswith("/messages")
        assert (
            request.url.params["q"] == "in:anywhere {from:(example.invalid) to:(example.invalid)}"
        )
        return httpx.Response(200, json=payload)

    contact = {
        "recipient": "hiring@example.invalid",
        "company_domain": "example.invalid",
        "professional": True,
        "source_evidence_sha256": "1" * 64,
    }
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        if allowed:
            result = contact_clearance.check_company(
                client, Path("unused"), "synthetic@example.invalid", contact
            )
            assert result["matched_message_count"] == 0
            assert result["external_legacy_completeness_claimed"] is False
        else:
            with pytest.raises(ApplicationError, match="correspondence_hold"):
                contact_clearance.check_company(
                    client, Path("unused"), "synthetic@example.invalid", contact
                )
    assert len(calls) == 1


@pytest.mark.integration
def test_host_lock_cooldown_and_independent_channels(browser_db, monkeypatch):
    from app.dashboard.product import state

    with browser_db.begin() as s:
        row = state(s)
        row.data = {**row.data, "campaign_runtime": {}}
    calls = []
    now = datetime.now(UTC)
    monkeypatch.setattr(
        operational,
        "authority",
        lambda *a: (
            SimpleNamespace(campaign_id="synthetic", expires_at=now + timedelta(days=1)),
            {},
        ),
    )
    monkeypatch.setattr(operational, "services", lambda *a, **kw: kw["track"])

    def stopped(*a):
        raise ApplicationError("application_stop")

    monkeypatch.setattr(operational, "tick", stopped)
    app = SimpleNamespace(
        state=SimpleNamespace(discovery_refresh=lambda: calls.append("discovery"))
    )
    host = operational.OperationalHost(
        app, browser_db, {"approved_facts": {}, "assets": {}, "adapters": {}}, None
    )
    monkeypatch.setattr(
        host, "outreach", lambda: calls.append("outreach") or {"status": "synthetic"}
    )
    result = host.run_cycle()
    assert result["outreach"]["status"] == "synthetic"
    assert len(result["tracks"]) == 2 and result["monitoring"] == "disabled"
    assert host.run_cycle()["status"] == "hourly_cooldown"
    assert calls == ["discovery", "outreach"]
    from sqlalchemy import text

    with browser_db.kw["bind"].connect() as c:
        c.execute(text("SELECT pg_advisory_lock(hashtextextended('autonomous-hourly-host',0))"))
        try:
            assert host.run_cycle()["status"] == "already_running"
        finally:
            c.execute(
                text("SELECT pg_advisory_unlock(hashtextextended('autonomous-hourly-host',0))")
            )


def test_asset_loader_returns_verified_playwright_payload(tmp_path):
    import hashlib

    raw = b"%PDF-synthetic"
    expected = hashlib.sha256(raw).hexdigest()
    path = tmp_path / "Synthetic.pdf"
    path.write_bytes(raw)
    host = operational.OperationalHost(
        None,
        None,
        {
            "asset_paths": {expected: str(path)},
            "assets": {
                "ai": {"sha256": expected, "filename": "Synthetic.pdf", "status": "verified"}
            },
        },
        None,
    )
    assert host.asset(expected) == {
        "name": "Synthetic.pdf",
        "mimeType": "application/pdf",
        "buffer": raw,
    }
    path.write_bytes(b"changed")
    with pytest.raises(ApplicationError, match="asset_changed"):
        host.asset(expected)


@pytest.mark.integration
def test_contact_enrollment_preserves_window_and_is_idempotent(browser_db, monkeypatch):
    from app.applications.domain import digest
    from app.campaigns import execution, store
    from app.dashboard.product import state
    from test_campaign_contact_discovery import inputs
    from test_campaign_execution import setup

    budget, original, _, _ = setup(browser_db)
    _, job, cfg = inputs()
    cfg["approval_sha256"] = digest("standing user authorization")
    monkeypatch.setattr(operational, "BUDGET", budget)
    monkeypatch.setattr(execution, "control", lambda s: SimpleNamespace(stopped=True))
    monkeypatch.setattr(
        store,
        "activate_production",
        lambda s, m, a: store.activate_local(s, budget, m, a["manifest_sha256"]),
    )
    with browser_db.begin() as s:
        row = state(s)
        row.data = {**row.data, "outreach_candidates": []}
    host = operational.OperationalHost(
        SimpleNamespace(state=SimpleNamespace(catalog=[job])), browser_db, cfg, browser_db
    )
    host.enroll_contacts()
    with browser_db.begin() as s:
        first = store.current(s, budget)
        assert first["manifest"]["expires_at"] == original.model_dump(mode="json")["expires_at"]
        assert len(state(s).data["outreach_candidates"]) == 1
    host.enroll_contacts()
    with browser_db.begin() as s:
        assert store.current(s, budget)["generation"] == first["generation"]
