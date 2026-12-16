"""Mock employer receipt ledger; no production records or external requests."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import JSON, String, select, text
from sqlalchemy.orm import Mapped, mapped_column

from app.applications.domain import digest
from app.browser.control import BrowserBase, isolated


class MockReceipt(BrowserBase):
    __tablename__ = "mock_receipts"
    __table_args__ = {"schema": "browser_local"}
    attempt_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    application_id: Mapped[str] = mapped_column(String(36), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[dict] = mapped_column(JSON)


def record_response(sessions, binding, fields, expected, outcome):
    from app.browser.worker import need

    need(outcome in {"accepted", "rejected", "validation_failure"}, "invalid_mock_outcome")
    with sessions.begin() as s:
        isolated(s)
        s.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
            {"key": "mock-provider:" + binding["application_id"]},
        )
        fingerprint = digest({"binding": binding, "fields": fields})
        old = s.scalar(
            select(MockReceipt).where(MockReceipt.application_id == binding["application_id"])
        )
        if old:
            need(old.fingerprint == fingerprint, "mock_duplicate_application_conflict")
            return old.evidence
        if fields != expected:
            outcome = "validation_failure"
        evidence = {
            **binding,
            "simulated": True,
            "provider": "local_mock_portal",
            "receipt_id": "mock-" + uuid4().hex,
            "outcome": outcome,
            "captured_at": datetime.now(UTC).isoformat(),
            "request_sha256": fingerprint,
            "confirmation_text": {
                "accepted": "SYNTHETIC: application accepted by local mock employer",
                "rejected": "SYNTHETIC: local mock employer explicitly rejected application",
                "validation_failure": "SYNTHETIC: local mock employer rejected invalid form",
            }[outcome],
        }
        evidence["artifact_sha256"] = digest(evidence)
        s.add(
            MockReceipt(
                attempt_id=binding["attempt_id"],
                application_id=binding["application_id"],
                fingerprint=fingerprint,
                evidence=evidence,
            )
        )
        return evidence


def read_receipt(session, attempt_id):
    isolated(session)
    row = session.get(MockReceipt, attempt_id)
    return row.evidence if row else None
