"""Read-only presentation of the current operator's local records."""

from datetime import UTC, datetime, timedelta

from app.opportunities.search import fresh
from app.profiles import schema_v1 as db


def instant(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(UTC) if dt.tzinfo else None
    except ValueError:
        return None


def strings(values):
    return (
        [str(x)[:200] for x in values if isinstance(x, str)][:32]
        if isinstance(values, list)
        else []
    )


def details(job, match, track, now):
    policy = match.get("application_policy") or {}
    amount = job.get("compensation")
    pay = job.get("stipend")
    if isinstance(amount, dict) and amount.get("amount") is not None:
        pay = " ".join(
            str(amount[k]) for k in ("amount", "currency", "period") if amount.get(k) is not None
        )
    observed = instant(job.get("observed_at"))
    deadline = job.get("deadline") or job.get("application_deadline")
    end = instant(deadline)
    closed = bool(job.get("closed") or job.get("link_status") in {"closed", "removed"})
    freshness = (
        "Unknown"
        if not observed or observed > now
        else ("Within 24 hours" if fresh(job, now) else "Over 24 hours ago")
    )
    return dict(
        track=track,
        source=str(job.get("source") or ""),
        freshness="Stale capture" if job.get("stale") else freshness,
        compensation=str(pay or ""),
        duration=str(job.get("duration_months") or ""),
        due=str(deadline or ""),
        required=strings(job.get("required_skills") or job.get("skills")),
        eligibility=policy.get("eligibility") or job.get("eligibility"),
        evidence=strings(policy.get("hard_conflicts")) + strings(policy.get("information_gaps")),
        explanation=policy.get("explanation"),
        route=job["portal_route"].get("route"),
        availability="Closed" if closed else "Expired" if end and end < now else "",
        qualifications=strings(job.get("qualifications")),
        responsibilities=strings(job.get("responsibilities")),
    )


def revisions(s, profiles):
    return s.execute(
        profiles.rows(db.versions).order_by(db.versions.c.revision.desc()).limit(12)
    ).all()


def home(data, agenda, versions, now, catalog):
    recent = []
    priorities = []

    def add(group, title, status, at):
        when = instant(at)
        if when:
            recent.append(dict(group=group, title=title, status=status, at=when.isoformat()))

    def task(rank, title, reason, to, at=None):
        priorities.append((rank, at or "", dict(title=title, reason=reason, to=to, at=at)))

    for v in versions:
        add("Profile", f"Revision {v.revision}", v.reason, v.created_at.isoformat())
    for a in agenda["applications"]:
        title = a["company"] + " · " + a["title"]
        add("Applications", title, a["status"], a["at"])
        if a["status"] in {"failed", "blocked"}:
            task(
                1,
                title,
                "Review the " + a["status"] + " operation before taking action",
                "/applications",
            )
    reasons = {
        "reconciliation": "Held · Verify the outcome manually. Do not retry.",
        "approval": "Review exact package before approval",
        "draft": "Check draft content before approval",
        "confirmation": "Confirm missing information",
    }
    for a in agenda["actions"]:
        task(
            0 if a["kind"] == "reconciliation" else 4,
            a["company"] + " · " + a["title"],
            reasons[a["kind"]],
            "/calendar"
            if a["id"].startswith("agenda-")
            else "/desk"
            if a["id"].startswith("desk-")
            else "/applications",
        )
    for e in agenda["events"]:
        at = instant(e["at"])
        if at and now <= at <= now + timedelta(hours=72):
            task(
                2 if at <= now + timedelta(hours=24) else 3,
                e["title"],
                e["kind"].capitalize() + " within 72 hours",
                "/calendar",
                e["at"],
            )
    for d in data.get("writing", []):
        if d.get("external_action") is False:
            add(
                "Drafts",
                d["title"],
                "Review pending" if d.get("requires_review") else "Recorded",
                d.get("at"),
            )
    for e in data.get("events", [])[-100:]:
        if e.get("action") in {"save", "unsave"} and e.get("key") in catalog:
            add(
                "Saved",
                catalog[e["key"]],
                "Saved" if e["action"] == "save" else "Removed",
                e.get("at"),
            )
        elif e.get("action") in {"plan_cycle", "planning_stop", "prepare"}:
            add("Planning", "Local planning", e["action"], e.get("at"))
    return {
        "recent": sorted(recent, key=lambda x: x["at"], reverse=True)[:24],
        "priorities": [t[2] for t in sorted(priorities, key=lambda x: x[:2])],
    }
