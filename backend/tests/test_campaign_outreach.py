# ruff: noqa: F811
"""Campaign-derived permissions exercise the existing restricted Gmail HTTP transport."""

from datetime import timedelta

import pytest
from app.applications.budgets import Limits, configure
from app.applications.domain import ApplicationError, digest
from app.campaigns.outreach import permission
from app.campaigns.store import activate_local, revoke
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from sqlalchemy import text
from test_campaign_authorization import objects
from test_controlled_outreach_executor import (
    ACCOUNT,
    CUTOVER,
    NOW,
    Provider,
    baseline,
    db,  # noqa: F401
    package,
)  # noqa: F401

pytestmark = pytest.mark.integration
BUDGET = "sandbox-outreach-campaign"


def setup(sessions, *, unknown=False, limit=10):
    m, _ = objects(NOW)
    m.outreach_account_sha256 = digest(ACCOUNT)
    m.outreach_limit = limit
    contacts = [
        {
            "recipient": f"jobs@company{i}.invalid",
            "company_domain": f"company{i}.invalid",
            "professional": True,
            "opt_out": False,
            "checked_at": NOW.isoformat(),
        }
        for i in range(3)
    ]
    m.verified_contact_hashes = [digest(c) for c in contacts]
    p = package()
    m.answer_hashes = {"subject": digest(p.subject), "body": digest(p.body)}
    with sessions.begin() as s:
        s.execute(text("DELETE FROM budget_reservations WHERE budget_id=:id"), {"id": BUDGET})
        s.execute(text("DELETE FROM campaign_budgets WHERE id=:id"), {"id": BUDGET})
        configure(s, BUDGET, Limits(outreach=limit))
        activate_local(s, BUDGET, m, m.fingerprint(), now=NOW)
        b = baseline(unenumerated_upper_bound=None if unknown else 0)
        ledger.baseline(s, b, NOW)
        if not unknown:
            ledger.set_stop(
                s,
                ACCOUNT,
                False,
                expected_epoch=ledger.control(s, ACCOUNT).epoch,
                approval_hash=CUTOVER,
                now=NOW,
            )
    return contacts


def request(sessions, contact, op):
    p = package(recipient=contact["recipient"], company_domain=contact["company_domain"])
    with sessions.begin() as s:
        a = permission(s, BUDGET, p, op, contact_evidence=contact, now=NOW)
        ledger.reserve(s, p, a, NOW)
    return p, a


def test_one_standing_grant_multiple_messages_no_per_message_human_approval(db):
    contacts = setup(db, limit=2)
    for index in range(2):
        op = f"campaign-operation-{index}"
        request(db, contacts[index], op)
        provider = Provider()
        result = ledger.dispatch(db, op, provider.adapter(), clock=lambda: NOW)
        assert result["status"] == "accepted"
        assert (
            ledger.dispatch(db, op, provider.adapter(), clock=lambda: NOW)["status"] == "accepted"
        )
        assert provider.post_count() == 1
        provider.client.close()
    with pytest.raises(CommunicationError, match="capacity"):
        request(db, contacts[2], "third-over-capacity")


def test_unknown_capacity_and_revocation_fail_closed(db):
    contacts = setup(db, unknown=True)
    with pytest.raises(CommunicationError, match="unknown_campaign_capacity"):
        request(db, contacts[0], "unknown")
    contacts = setup(db)
    request(db, contacts[0], "revoke-me")
    with db.begin() as s:
        revoke(s, BUDGET, 1, now=NOW)
    provider = Provider()
    with pytest.raises(ApplicationError, match="not_active"):
        ledger.dispatch(db, "revoke-me", provider.adapter(), clock=lambda: NOW)
    assert provider.post_count() == 0
    provider.client.close()


def test_unknown_outcome_never_retries_and_optout_blocks(db):
    contacts = setup(db)
    request(db, contacts[0], "lost-ack")
    provider = Provider("network")
    assert (
        ledger.dispatch(db, "lost-ack", provider.adapter(), clock=lambda: NOW)["status"]
        == "uncertain"
    )
    assert (
        ledger.dispatch(db, "lost-ack", provider.adapter(), clock=lambda: NOW)["status"]
        == "uncertain"
    )
    assert provider.post_count() == 1
    with db.begin() as s:
        ledger.opt_out(s, ACCOUNT, contacts[1]["recipient"], NOW)
    with pytest.raises(CommunicationError, match="opted_out"):
        request(db, contacts[1], "optout")
    with db() as s:
        assert ledger.usage(s, ACCOUNT, NOW.date().isoformat()) == 1
    provider.client.close()


def test_contact_scope_and_expiration(db):
    contacts = setup(db)
    with pytest.raises(ApplicationError, match="professional_contact"):
        request(db, {**contacts[0], "recipient": "guess@company0.invalid"}, "guess")
    p = package(recipient=contacts[0]["recipient"], company_domain=contacts[0]["company_domain"])
    with pytest.raises(ApplicationError, match="expired"), db.begin() as s:
        permission(
            s, BUDGET, p, "expired", contact_evidence=contacts[0], now=NOW + timedelta(days=2)
        )


def test_contact_refresh_and_factual_personalization_do_not_require_new_grant(db):
    contacts = setup(db)
    contact = {**contacts[0], "source_evidence_sha256": "a" * 64}
    with db.begin() as s:
        from app.campaigns.store import authority

        m, _ = authority(s, BUDGET, "outreach", NOW)
        m.verified_contact_hashes = [
            digest(
                {
                    k: contact[k]
                    for k in (
                        "recipient",
                        "company_domain",
                        "professional",
                        "source_evidence_sha256",
                    )
                }
            )
        ]
        m.answer_hashes["experience"] = digest("Synthetic approved experience")
        m.answer_templates["inquiry"] = "My experience: {experience}."
        activate_local(s, BUDGET, m, m.fingerprint(), now=NOW)
    p = package(
        recipient=contact["recipient"],
        company_domain=contact["company_domain"],
        body="My experience: Synthetic approved experience.",
    )
    recipes = {
        "body": {"template": "inquiry", "facts": {"experience": "Synthetic approved experience"}}
    }
    with db.begin() as s:
        a = permission(
            s,
            BUDGET,
            p,
            "personalized",
            contact_evidence={**contact, "checked_at": (NOW + timedelta(minutes=1)).isoformat()},
            now=NOW + timedelta(minutes=1),
            recipes=recipes,
        )
        assert a.campaign_authority["generation"] == 2
        assert a.campaign_authority["recipes"] == recipes
        with pytest.raises(ApplicationError, match="unsupported_candidate_answer"):
            permission(
                s,
                BUDGET,
                p,
                "invented",
                contact_evidence=contact,
                now=NOW,
                recipes={"body": {"template": "inquiry", "facts": {"experience": "Invented fact"}}},
            )
