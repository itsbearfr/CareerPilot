"""Activation policy remains independent of inaccessible legacy state."""

from datetime import timedelta

import httpx
import pytest
from app.adapters.aggregators import AggregatorAdapter, normalize
from app.adapters.base import SourceError
from app.applications.domain import digest
from app.core.config import SourceConfig
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from test_campaign_outreach import request, setup
from test_controlled_outreach_executor import ACCOUNT, CUTOVER, NOW, Provider, db  # noqa: F401


def test_freehire_original_url_not_guessed_and_tracking_never_submission():
    source = SourceConfig(id="freehire", adapter="freehire", board="india", company="Aggregator")
    row = {
        "public_slug": "ai-intern-example",
        "company": "Example",
        "title": "AI Intern",
        "url": "",
        "apply_url": "https://freehire.me/api/v1/go/example",
        "location": "India",
    }
    n = normalize(row, source, NOW)
    assert str(n.application_url) == "https://freehire.me/jobs/ai-intern-example"
    assert n.source_metadata["original_application_url"] is None
    assert n.source_metadata["original_employer_verification_required"]
    assert not n.source_metadata["tracking_action_is_submission"]


def test_github_reuse_permission_blocks_network():
    source = SourceConfig(
        id="github",
        adapter="github_tracker",
        board="Sarthzk",
        company="Tracker",
        mode="live",
        live_enabled=True,
        provenance="https://github.com/Sarthzk/internship-tracker",
    )

    def fail(r):
        pytest.fail("No data request before written permission")

    with httpx.Client(transport=httpx.MockTransport(fail)) as client:
        with pytest.raises(SourceError, match="written_permission"):
            AggregatorAdapter(None, client).fetch(source)


def test_freehire_pagination_filter_and_closed_evidence():
    source = SourceConfig(
        id="freehire",
        adapter="freehire",
        board="india",
        company="Aggregator",
        page_size=1,
        max_requests=2,
    )

    def reply(r):
        offset = int(r.url.params["offset"])
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "public_slug": f"role-{offset}",
                        "title": "AI Intern",
                        "company": "Example",
                        "closed_at": "2026-01-01" if offset else None,
                    }
                ],
                "meta": {"total": 2},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        batch = AggregatorAdapter(None, client).fetch(source)
    assert batch.received == 2 and len(batch.jobs) == 1 and batch.skipped == 1
    assert not batch.evidence["complete_snapshot"]


@pytest.mark.integration
def test_prospective_outreach_preserves_unknowns_and_counts_cp_operations(db):  # noqa: F811
    contacts = setup(db, unknown=True)
    policy = {
        "scope": "careerpilot_prospective_only",
        "actor": "user",
        "legacy_external_unknown": True,
        "limit": 10,
        "approval_sha256": digest("explicit prospective policy"),
        "starts_at": NOW.isoformat(),
        "expires_at": (NOW + timedelta(days=7)).isoformat(),
    }
    with db.begin() as s:
        c = ledger.control(s, ACCOUNT)
        c.data = {
            **c.data,
            "baseline": {**c.data["baseline"], "exclusive_execution_verified": False},
        }
        original = ledger.control(s, ACCOUNT).data["baseline"].copy()
        ledger.install_prospective_policy(s, ACCOUNT, policy, NOW)
        ledger.set_stop(
            s,
            ACCOUNT,
            False,
            expected_epoch=ledger.control(s, ACCOUNT).epoch,
            approval_hash=CUTOVER,
            now=NOW,
        )
        assert ledger.control(s, ACCOUNT).data["baseline"] == original
        assert original["unenumerated_upper_bound"] is None
        assert not original["exclusive_execution_verified"]
        assert ledger.accounting(s, ACCOUNT, NOW)["legacy_external_upper_bound"] is None
    request(db, contacts[0], "prospective-first")
    provider = Provider()
    assert (
        ledger.dispatch(db, "prospective-first", provider.adapter(), clock=lambda: NOW)["status"]
        == "accepted"
    )
    assert provider.post_count() == 1
    with db() as s:
        assert ledger.usage(s, ACCOUNT, NOW.date().isoformat(), prospective=True) == 1
        with pytest.raises(CommunicationError, match="expired"):
            ledger.accounting(s, ACCOUNT, NOW + timedelta(days=8))
    provider.client.close()
