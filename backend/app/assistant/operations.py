"""Bounded read-only evidence from authoritative ledgers. Never invokes campaign tick."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from app.applications.production import BUDGET, capacity
from app.campaigns.store import current
from app.models import Application, IncomingCommunication, RecruiterContact
from app.outreach.execution_models import Control, Legacy, Operation
from app.repositories.planning import PlanningState

IST = ZoneInfo("Asia/Kolkata")


def snapshot(sessions, outreach_sessions=None, now=None):
    now = now or datetime.now(UTC)
    day = now.astimezone(IST).date()
    result = {
        "checked_at": now.isoformat(),
        "day_ist": str(day),
        "requested_ceiling": 30,
        "external_action": False,
        "legacy_activity": "unknown_preserved",
        "outreach_available": outreach_sessions is not None,
        "sources": [],
    }
    with sessions() as s:
        row = s.get(PlanningState, "operator")
        state = row.data if row else {}
        reports = state.get("operational_reports", [])
        latest = reports[-1] if reports else None
        result.update(
            last_cycle=latest,
            data_current_through=latest.get("at") if latest else None,
            monitoring=latest.get("monitoring", {}) if latest else {"status": "not_observed"},
            source_status=state.get("discovery_status", "unknown"),
            followups=state.get("followup_schedule", state.get("followups", [])),
            contact_verification=state.get("contact_verification", {}),
        )
        result["company_prospects"] = state.get("company_prospects", [])
        verification = result["contact_verification"]
        contacts = (
            s.scalars(
                select(RecruiterContact).where(RecruiterContact.id.in_(list(verification)[:200]))
            ).all()
            if verification
            else []
        )
        result["contact_holds"] = [
            {"id": c.id, "company": c.company_key, **verification[c.id]} for c in contacts
        ]
        result["portal_submitted"] = s.scalar(
            select(func.count())
            .select_from(Application)
            .where(Application.status == "submitted", Application.mode == "assisted")
        )
        messages = s.scalars(
            select(IncomingCommunication)
            .where(
                IncomingCommunication.classification["source"].as_string()
                == "campaign_gmail_readonly"
            )
            .order_by(IncomingCommunication.received_at.desc())
            .limit(200)
        ).all()
        result["messages"] = [
            {
                "id": m.message_id,
                "thread_id": m.thread_id,
                "subject": m.original.get("subject", ""),
                "body": m.original.get("body", "")[:12000],
                "category": m.classification.get("category", "unknown"),
                "classification": m.classification,
                "received_at": m.received_at.isoformat(),
                "url": "https://mail.google.com/mail/u/0/#all/" + m.message_id,
            }
            for m in messages
            if m.classification.get("category") != "outbound"
        ]
        result["message_selection"] = "Latest 200 synchronized campaign messages; no new Gmail read"
        if s.get_bind().url.database == "careerpilot_applications":
            authority = current(s, BUDGET)
            result.update(
                application_stop=s.scalar(
                    text("select stopped from application_execution.control")
                ),
                capacity=capacity(s),
                expiry=authority["manifest"]["expires_at"] if authority else None,
            )
        else:
            result.update(application_stop=True, capacity=None, expiry=None, isolated=True)
        result["sources"].append(
            {
                "id": "application-ledger",
                "url": "/api/product",
                "title": "PostgreSQL application ledger",
            }
        )
    result["fresh_monitoring"] = False
    try:
        through = datetime.fromisoformat(result["data_current_through"])
        monitor = result["monitoring"]
        result["fresh_monitoring"] = (
            timedelta(0) <= now - through < timedelta(hours=2)
            and monitor.get("status") == "complete"
            and monitor.get("coverage_gaps") == 0
        )
    except (ValueError, TypeError, AttributeError):
        pass
    if outreach_sessions:
        with outreach_sessions() as s:
            controls = s.scalars(select(Control)).all()
            result["effective_ceiling"] = min(
                (r.data.get("prospective_policy", {}).get("limit", 10) for r in controls), default=0
            )
            result["outreach_stop"] = any(c.stopped for c in controls) if controls else True
            result["outreach_weekdays_only"] = not controls or any(
                c.data.get("prospective_policy", {}).get("weekday_only") is not False
                for c in controls
            )
            result["accepted_total"] = s.scalar(
                select(func.count()).select_from(Operation).where(Operation.status == "accepted")
            )
            result["uncertain_total"] = s.scalar(
                select(func.count())
                .select_from(Operation)
                .where(Operation.status.in_(["dispatching", "uncertain"]))
            )
            rows = s.scalars(select(Operation).limit(1000)).all()
            result["operation_coverage_complete"] = len(rows) < 1000
            records, today, used = [], 0, 0
            week_start = day - timedelta(days=day.weekday())
            for r in rows:
                data, package = r.data, r.data.get("package", {})
                at = data.get("began_at")
                try:
                    sent_day = date.fromisoformat(data["accepted_day"])
                except (ValueError, TypeError, KeyError):
                    sent_day = None
                accepted = r.status == "accepted"
                if accepted and sent_day == day:
                    today += 1
                used += r.status in {"reserved", "dispatching", "uncertain"} or (
                    accepted and str(day) in {data.get("day"), data.get("accepted_day")}
                )
                records.append(
                    {
                        "id": r.id,
                        "company": package.get("company_domain", "unknown"),
                        "status": r.status,
                        "accepted_at": at,
                        "accepted_day": str(sent_day) if sent_day else None,
                        "timestamp_basis": (
                            "Dispatch start; accepted_day identifies the IST accounting day"
                        ),
                        "accepted": accepted,
                        "kind": "followup" if package.get("reply") else "internship_enquiry",
                        "in_current_ist_week": bool(
                            accepted and sent_day and week_start <= sent_day <= day
                        ),
                        "delivery": data.get("delivery", "unknown"),
                        "monitoring": data.get("monitoring", {}),
                        "hold": data.get("followup_hold", data.get("reconciliation", {})),
                        "url": "https://mail.google.com/mail/u/0/#all/"
                        + data.get("receipt", {}).get("threadId", ""),
                    }
                )
            result["outreach_records"] = records
            result["accepted_today"] = today if len(rows) < 1000 else None
            legacy = s.scalars(select(Legacy)).all()
            used += sum(r.data.get("state") in {"pending", "uncertain"} for r in legacy)
            result["outreach_capacity_used"] = used if len(rows) < 1000 else None
            result["outreach_remaining"] = (
                max(0, result["effective_ceiling"] - used) if len(rows) < 1000 else None
            )
            result["weekday_sending_day"] = day.weekday() < 5
            result["sending_day_allowed"] = (
                not result["outreach_weekdays_only"] or day.weekday() < 5
            )
            result["sendable_capacity_today"] = (
                result["outreach_remaining"]
                if result["sending_day_allowed"] and not result["outreach_stop"]
                else 0
            )
            result["budget_scope"] = (
                "Prospective CareerPilot accounting including recorded "
                "uncertainty; inaccessible legacy activity remains unknown."
            )
            result["followups_sent"] = (
                sum(r["accepted"] and r["kind"] == "followup" for r in records)
                if len(rows) < 1000
                else None
            )
            result["bounces"] = (
                sum(r["delivery"] == "bounced" for r in records) if len(rows) < 1000 else None
            )
            result["eligible_queued_contacts"] = (
                None  # Verification counts are not dispatch eligibility.
            )
            result["eligible_queue_reason"] = (
                "No durable cleared-send queue; each contact must pass fresh per-"
                "send checks. Registry verification alone is insufficient."
            )
            result["hold_reason"] = (
                "Historical bounce veto prevents stage increase; recovery amendment not approved"
                if any(r["delivery"] == "bounced" for r in records)
                else "Per-send eligibility and current monitoring still required"
            )
            result["sources"].append(
                {
                    "id": "outreach-ledger",
                    "url": "/api/workflows",
                    "title": "PostgreSQL outreach ledger; Gmail acceptance is not delivery",
                }
            )
    return result
