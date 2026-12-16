"""Persistent local alerts derived from synchronized correspondence, never calendar actions."""

import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.applications.domain import digest


def classify(item):
    text = item.get("subject", "") + "\n" + item.get("body", "")
    lowered = text.casefold()
    category = item.get("category", "unknown")
    kind = (
        "cancellation"
        if re.search(r"\bcancelled\b|\bcanceled\b", lowered)
        else "reschedule"
        if "reschedul" in lowered
        else "confirmed_meeting"
        if re.search(
            r"interview (?:is |has been )?(?:confirmed|scheduled)|confirmed (?:meeting|interview)",
            lowered,
        )
        else "availability_request"
        if re.search(r"(?:share|send|provide|choose).{0,35}(?:availability|slot)", lowered)
        else "interview_invitation"
        if category == "interview" or "interview" in lowered
        else "assessment_deadline"
        if category == "assessment" or "assessment" in lowered
        else "application_deadline"
        if "deadline" in lowered
        else "application_confirmation"
        if category in {"application_confirmation", "confirmation"}
        else "rejection"
        if category == "rejection"
        else "recruiter_question"
        if "?" in text or re.search(r"\b(?:please|provide|send us|let us know)\b", lowered)
        else "recruiter_reply"
    )
    # Accept only explicit ISO instants with timezone; other text remains a human question.
    times = re.findall(
        r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})\b", text
    )
    # Unambiguous named month + year + clock + explicit zone only; no relative dates.
    named = re.findall(
        r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)"
        r" \d{1,2},? \d{4}(?: at)? \d{1,2}:\d{2} (?:AM|PM) (?:UTC|GMT|IST)\b",
        text,
        re.I,
    )
    for original in named:
        cleaned = original.replace(",", "").replace(" at ", " ")
        try:
            dt = datetime.strptime(cleaned.rsplit(" ", 1)[0], "%B %d %Y %I:%M %p")
            zone = ZoneInfo("Asia/Kolkata") if cleaned.upper().endswith(" IST") else UTC
            times.append(dt.replace(tzinfo=zone).isoformat())
        except ValueError:
            pass
    confirmed = None
    if len(set(times)) == 1 and kind in {
        "confirmed_meeting",
        "assessment_deadline",
        "application_deadline",
    }:
        try:
            confirmed = datetime.fromisoformat(times[0].replace("Z", "+00:00")).isoformat()
        except ValueError:
            pass
    return {
        "kind": kind,
        "requires_action": kind
        not in {"application_confirmation", "rejection", "recruiter_reply", "cancellation"},
        "confirmed_at": confirmed,
        "original_time": (named[0] if named else times[0]) if confirmed else None,
        "source_received_at": item.get("received_at", ""),
        "time_requires_confirmation": not confirmed,
        "source_wording": text[:12000],
        "source_url": item.get("url"),
        "source_id": item["id"],
        "thread_id": item["thread_id"],
    }


def sync(data, messages, now=None):
    now = now or datetime.now(UTC)
    alerts = dict(data.get("alerts", {}))
    for item in sorted(messages, key=lambda m: m["received_at"]):
        if item.get("category") in {"outbound", "delivery_failed", "delivery_delayed", "opt_out"}:
            continue
        thread = item["thread_id"]
        event = classify(item)
        key = "message:" + item["id"]
        # A newer thread event supersedes old reminders, without deleting the audit evidence.
        for old_key, old in list(alerts.items()):
            if (
                event["kind"] in {"cancellation", "reschedule", "confirmed_meeting"}
                and old.get("thread_id") == thread
                and old.get("source_id") != item["id"]
                and old.get("source_received_at", "") < item["received_at"]
            ):
                alerts[old_key] = {**old, "superseded": True}
        if key not in alerts:
            alerts[key] = {
                **event,
                "id": key,
                "created_at": now.isoformat(),
                "due_at": now.isoformat(),
                "acknowledged": False,
                "superseded": False,
                "test": False,
            }
        if event["confirmed_at"]:
            at = datetime.fromisoformat(event["confirmed_at"])
            for hours in data.get("reminder_hours", [24, 1]):
                rid = key + ":reminder:" + str(hours)
                due = at - timedelta(hours=hours)
                if rid not in alerts:
                    alerts[rid] = {
                        **event,
                        "id": rid,
                        "created_at": now.isoformat(),
                        "due_at": due.isoformat(),
                        "event_ist": at.astimezone(ZoneInfo("Asia/Kolkata")).isoformat(),
                        "reminder_hours": hours,
                        "catch_up": due < now,
                        "acknowledged": False,
                        "superseded": False,
                        "test": False,
                    }
                alerts[rid]["expired_event"] = at < now
    # Preference changes retire reminders, preserving their original audit records.
    for alert in alerts.values():
        if alert.get("reminder_hours") and alert["reminder_hours"] not in data.get(
            "reminder_hours", [24, 1]
        ):
            alert["superseded"] = True
    data["alerts"] = alerts
    return data


def visible(data, now=None):
    now = now or datetime.now(UTC)
    return [
        a
        for a in data.get("alerts", {}).values()
        if not a.get("superseded")
        and not a.get("acknowledged")
        and datetime.fromisoformat(a["due_at"]) <= now
    ]


def test_alert(data, operation_id, now=None):
    now = now or datetime.now(UTC)
    key = "test:" + digest(operation_id)[:32]
    data.setdefault("alerts", {}).setdefault(
        key,
        {
            "id": key,
            "source_id": key,
            "thread_id": key,
            "kind": "TEST deadline notification",
            "source_wording": "TEST ONLY: local deadline alert. No employer event or booking.",
            "due_at": now.isoformat(),
            "created_at": now.isoformat(),
            "test": True,
            "acknowledged": False,
            "superseded": False,
        },
    )
    return key
