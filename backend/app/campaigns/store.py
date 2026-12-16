"""Immutable grant/revocation events in the existing CampaignBudget history.

No new execution ledger or database. Local activation is isolated. Production
activation is operator-only after explicit user approval; no activation HTTP endpoint.
"""

from datetime import UTC, datetime

from sqlalchemy import select, text

from app.applications.budgets import isolated
from app.applications.domain import digest
from app.campaigns.authorization import Manifest, require
from app.models import CampaignBudget


def lock(session, budget_id):
    url = session.get_bind().url
    if url.database == "careerpilot_applications":
        require(
            url.host in {"localhost", "127.0.0.1"}
            and url.get_backend_name() == "postgresql"
            and session.scalar(text("select current_database()")) == url.database,
            "campaign_database_mismatch",
        )
        require(budget_id == "careerpilot-prospective-applications", "production_budget_mismatch")
    else:
        isolated(session)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "budget:" + budget_id},
    )


def current(session, budget_id):
    row = session.get(CampaignBudget, budget_id)
    require(row is not None, "campaign_budget_missing")
    return next((x for x in reversed(row.history) if x.get("kind") == "campaign_authority"), None)


def activate_local(session, budget_id, manifest, approved_manifest_hash, *, now=None):
    isolated(session)
    require(manifest.mode == "local_verification", "production_activation_not_authorized")
    return _activate(session, budget_id, manifest, approved_manifest_hash, now=now)


def activate_production(session, manifest, approval, *, now=None):
    """Operator-only installation after a separate explicit consolidated approval.

    No HTTP endpoint, automatic call or STOP release. The local operator is trusted to
    record the user's actual approval; a manifest or webpage cannot grant itself authority.
    """
    from app.applications.production import BUDGET, check_database
    from app.campaigns.execution import control

    check_database(session)
    c = control(session)
    require(c.stopped, "stop_required_during_activation")
    require(
        manifest.mode == "production"
        and approval.get("approved") is True
        and approval.get("actor") == "user"
        and approval.get("action") == "activate_campaign_execution"
        and approval.get("manifest_sha256") == manifest.fingerprint()
        and isinstance(approval.get("approval_record_sha256"), str)
        and len(approval["approval_record_sha256"]) == 64,
        "explicit_consolidated_activation_required",
    )
    result = _activate(session, BUDGET, manifest, approval["manifest_sha256"], now=now)
    # Audit approval evidence without copying conversation text or private facts into logs.
    row = session.get(CampaignBudget, BUDGET)
    row.history = [
        *row.history,
        {
            "kind": "campaign_activation_receipt",
            "manifest_sha256": manifest.fingerprint(),
            "approval_record_sha256": approval["approval_record_sha256"],
        },
    ]
    session.flush()
    return result


def _activate(session, budget_id, manifest, approved_manifest_hash, *, now=None):
    lock(session, budget_id)
    now = now or datetime.now(UTC)
    require(manifest.fingerprint() == approved_manifest_hash, "campaign_approval_mismatch")
    require(manifest.starts_at <= now < manifest.expires_at, "campaign_expired_or_not_started")
    row = session.scalar(
        select(CampaignBudget).where(CampaignBudget.id == budget_id).with_for_update()
    )
    require(row is not None, "campaign_budget_missing")
    ceilings = {
        "eligibility": manifest.evaluation_limit,
        "preparation": manifest.preparation_limit,
        "submission": manifest.application_limit,
        "outreach": manifest.outreach_limit,
    }
    require(all(row.config[k] <= v for k, v in ceilings.items()), "budget_exceeds_campaign")
    old = current(session, budget_id)
    if old and old["state"] == "active" and old["manifest_sha256"] == approved_manifest_hash:
        return old
    event = {
        "kind": "campaign_authority",
        "state": "active",
        "generation": (old["generation"] if old else 0) + 1,
        "manifest": manifest.model_dump(mode="json"),
        "manifest_sha256": approved_manifest_hash,
        "at": now.isoformat(),
    }
    row.history = [*row.history, event]
    session.flush()
    return event


def revoke(session, budget_id, expected_generation, *, now=None):
    lock(session, budget_id)
    old = current(session, budget_id)
    require(
        old is not None and old["generation"] == expected_generation, "campaign_version_conflict"
    )
    row = session.get(CampaignBudget, budget_id)
    event = {
        **old,
        "state": "revoked",
        "generation": expected_generation + 1,
        "at": (now or datetime.now(UTC)).isoformat(),
    }
    row.history = [*row.history, event]
    session.flush()
    return event


def authority(session, budget_id, action, now, expected=None):
    # Worker already holds control before this budget lock (same ordering as reservations).
    lock(session, budget_id)
    event = current(session, budget_id)
    require(event is not None and event["state"] == "active", "campaign_not_active")
    manifest = Manifest.model_validate(event["manifest"])
    require(manifest.fingerprint() == event["manifest_sha256"], "campaign_manifest_modified")
    manifest.check(action, now)
    if expected:
        require(
            expected["generation"] == event["generation"]
            and expected["manifest_sha256"] == manifest.fingerprint(),
            "campaign_authority_fenced",
        )
    return manifest, {
        "budget_id": budget_id,
        "generation": event["generation"],
        "manifest_sha256": manifest.fingerprint(),
    }


def report(session, budget_id):
    event = current(session, budget_id)
    return {
        "budget_id": budget_id,
        "state": event["state"] if event else "unapproved",
        "generation": event["generation"] if event else 0,
        "manifest_sha256": event["manifest_sha256"] if event else None,
        "live_execution_enabled": False,
        "authority_hash": digest(event) if event else None,
    }


def set_production_stop(session, stopped, *, approved_manifest_hash=None):
    """Operator-only existing STOP. Never clears legacy counts or arms Gmail."""
    from app.applications.production import BUDGET, check_database
    from app.campaigns.execution import control

    check_database(session)
    c = control(session)
    require(type(stopped) is bool, "invalid_stop_value")
    if not stopped:
        manifest, _ = authority(session, BUDGET, "apply", datetime.now(UTC))
        require(
            manifest.mode == "production" and manifest.fingerprint() == approved_manifest_hash,
            "approved_campaign_required_to_resume",
        )
        row = session.get(CampaignBudget, BUDGET)
        require(
            any(
                e.get("kind") == "campaign_activation_receipt"
                and e.get("manifest_sha256") == approved_manifest_hash
                for e in row.history
            ),
            "activation_receipt_required",
        )
    if c.stopped != stopped:
        import json

        event = {
            "kind": "campaign_stop_control",
            "stopped": stopped,
            "manifest_sha256": approved_manifest_hash,
            "at": datetime.now(UTC).isoformat(),
        }
        session.execute(
            text(
                "UPDATE application_execution.control SET stopped=:stopped, "
                "generation=generation+1, history=history || CAST(:event AS jsonb) "
                "WHERE id='applications'"
            ),
            {"stopped": stopped, "event": json.dumps([event])},
        )
    return {"stopped": stopped, "legacy_preserved": True, "outreach_unchanged": True}
