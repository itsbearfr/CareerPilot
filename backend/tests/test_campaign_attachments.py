# ruff: noqa: F811
"""Synthetic PDFs and synthetic Gmail only; exact bytes remain campaign-bound."""

import base64

import pytest
from app.applications.domain import ApplicationError
from app.campaigns.outreach import permission
from app.campaigns.store import activate_local, authority
from app.integrations.gmail_controlled_send import ControlledGmail, verify_sent
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_domain import Asset, mime, sha
from test_campaign_outreach import BUDGET, setup
from test_controlled_outreach_executor import NOW, Provider, credential, db, package  # noqa: F401


def prepared(sessions, authorize=True):
    contact = setup(sessions)[0]
    raw = b"%PDF-1.4\nSynthetic MIME integrity fixture only\n%%EOF"
    asset = Asset(filename="SyntheticResume.pdf", sha256=sha(raw), size_bytes=len(raw))
    p = package(
        recipient=contact["recipient"],
        company_domain=contact["company_domain"],
        attachments=[asset],
    )
    with sessions.begin() as s:
        m, _ = authority(s, BUDGET, "outreach", NOW)
        m.resume_hashes["ai"] = sha(raw)
        m.outreach_resume_hashes = [sha(raw)] if authorize else []
        activate_local(s, BUDGET, m, m.fingerprint(), now=NOW)
    return p, contact, {asset.filename: raw}


def test_attachment_campaign_binding_acceptance_and_no_resend(db):
    p, contact, assets = prepared(db)
    with db.begin() as s:
        a = permission(
            s, BUDGET, p, "resume-send", contact_evidence=contact, now=NOW, assets=assets
        )
        ledger.reserve(s, p, a, NOW, assets=assets)
    provider = Provider()
    adapter = ControlledGmail(
        provider.client, lambda a, c: credential(c), clock=lambda: NOW, assets=assets
    )
    result = ledger.dispatch(db, "resume-send", adapter, clock=lambda: NOW, assets=assets)
    assert result["status"] == "accepted"
    evidence = verify_sent(provider.resource(), p, "resume-send", "synthetic-message")
    assert evidence["attachment_sha256"] == p.attachments[0].sha256
    assert evidence["attachment_integrity_verified"] is True
    assert (
        ledger.dispatch(db, "resume-send", adapter, clock=lambda: NOW, assets=assets)["status"]
        == "accepted"
    )
    assert provider.post_count() == 1


def test_attachment_missing_authority_or_bytes_rejected(db):
    p, contact, assets = prepared(db, authorize=False)
    with pytest.raises(ApplicationError, match="resume_not_authorized"), db.begin() as s:
        permission(s, BUDGET, p, "resume-send", contact_evidence=contact, now=NOW, assets=assets)
    for supplied in ({}, {"SyntheticResume.pdf": b"%PDF-changed"}):
        with pytest.raises(CommunicationError):
            mime(p, "resume-send", supplied)


def test_attachment_provider_tamper_rejected(db):
    p, _, assets = prepared(db)
    raw = mime(p, "resume-send", assets)
    original = {
        "id": "m",
        "threadId": "t",
        "labelIds": ["SENT"],
        "raw": base64.urlsafe_b64encode(raw).decode(),
    }
    for changed in (
        raw.replace(b"SyntheticResume.pdf", b"Changed.pdf"),
        raw.replace(b"application/pdf", b"application/zip"),
        raw.replace(b"Synthetic internship inquiry", b"Changed subject"),
    ):
        with pytest.raises(ValueError, match="gmail_acceptance_readback_mismatch"):
            verify_sent(
                {**original, "raw": base64.urlsafe_b64encode(changed).decode()},
                p,
                "resume-send",
                "m",
            )


def test_attachment_uncertain_outcome_retains_one_attempt(db):
    p, contact, assets = prepared(db)
    with db.begin() as s:
        a = permission(
            s, BUDGET, p, "resume-lost-ack", contact_evidence=contact, now=NOW, assets=assets
        )
        ledger.reserve(s, p, a, NOW, assets=assets)
    provider = Provider("network")
    adapter = ControlledGmail(
        provider.client, lambda a, c: credential(c), clock=lambda: NOW, assets=assets
    )
    for _ in range(2):
        assert (
            ledger.dispatch(db, "resume-lost-ack", adapter, clock=lambda: NOW, assets=assets)[
                "status"
            ]
            == "uncertain"
        )
    assert provider.post_count() == 1
