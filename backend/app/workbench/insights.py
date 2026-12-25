"""Private calendar, deduplicated outcome statistics, and interview preparation."""

import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import Field

from app.opportunities.identity import legacy_key
from app.profiles.search import contains
from app.workbench.common import Revision, clock, confirmed, edit, history
from app.workbench.drafts import evidence, job_for
from app.workbench.planner import fingerprint
from app.workbench.studio import build


class Reminder(Revision):
    title: str = Field(min_length=1, max_length=120)
    kind: Literal["interview", "deadline", "assessment", "document", "review"]
    excerpt: str = Field(min_length=1, max_length=500)
    at: str = Field("", max_length=45)


def instant(value):
    try:
        d = datetime.fromisoformat(value)
        return d.astimezone(UTC) if d.tzinfo else None
    except (ValueError, TypeError):
        return None


def event(entry):
    times = re.findall(
        r"\b\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)\b", entry.excerpt
    )
    dt = instant(entry.at or (times[0] if len(times) == 1 else ""))
    at = dt.isoformat() if dt else None
    identity = fingerprint([entry.title.casefold(), entry.kind, at or entry.excerpt])
    return dict(id=identity, title=entry.title, kind=entry.kind, at=at, excerpt=entry.excerpt)


def ical(events, now, *, selected=False):
    def stamp(dt):
        return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")

    def fold(line):
        part = ""
        for c in line:
            if len((part + c).encode()) > 74:
                yield part
                part = " "
            part += c
        yield part

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//CareerPilot//Local review//EN"]
    for item in {
        e["id"]: e for e in events if instant(e.get("at")) or selected and e.get("date")
    }.values():
        title = (
            " ".join(item["title"].splitlines())
            .replace("\\", "\\\\")
            .replace(",", "\\,")
            .replace(";", "\\;")
        )
        if selected:
            title = (
                item["title"]
                .replace("\\", "\\\\")
                .replace(",", "\\,")
                .replace(";", "\\;")
                .replace("\r", "")
                .replace("\n", "\\n")
            )
        lines.extend(
            [
                "BEGIN:VEVENT",
                "UID:" + fingerprint(item["id"]) + "@careerpilot.invalid",
                "DTSTAMP:" + stamp(now),
                *(
                    [
                        f"SEQUENCE:{item['revision']}",
                        "STATUS:"
                        + (
                            "CANCELLED"
                            if item["state"] == "cancelled"
                            else "CONFIRMED"
                            if item["state"] in ("confirmed", "rescheduled")
                            else "TENTATIVE"
                        ),
                    ]
                    if selected
                    else []
                ),
                "DTSTART;VALUE=DATE:" + item["date"].replace("-", "")
                if selected and item.get("date")
                else "DTSTART:" + stamp(instant(item["at"])),
                "SUMMARY:" + title,
                "END:VEVENT",
            ]
        )
    return "\r\n".join(part for line in [*lines, "END:VCALENDAR", ""] for part in fold(line))


def outcomes(rows, start, end):
    unique = {
        r["id"]: r
        for r in rows
        if not r.get("synthetic") and r.get("related") and start <= r["at"] < end
    }
    counts = Counter()
    first, replies = {}, {}
    groups = defaultdict(lambda: defaultdict(Counter))
    kinds = ("enquiry", "followup", "accepted", "bounce", "human", "interview", "offer")
    for r in sorted(unique.values(), key=lambda x: x["at"]):
        k = r["kind"]
        if k not in kinds:
            continue
        counts[k] += 1
        for dimension in ("source", "company", "role", "resume", "strategy"):
            groups[dimension][r.get(dimension) or "unknown"][k] += 1
        if k == "enquiry":
            first.setdefault(r["thread"], r["at"])
        if k == "human" and r["thread"] in first:
            replies.setdefault(r["thread"], (r["at"] - first[r["thread"]]).total_seconds() / 3600)
    return dict(
        counts={k: counts[k] for k in kinds},
        threads=len(first),
        pending=len(first) - len(replies),
        median_hours=median(replies.values()) if replies else None,
        groups=dict(groups),
    )


def demand(jobs, facts, start, end):
    skills = [f.value for f in facts if f.kind == "skill"]
    listings = {
        legacy_key(j): j
        for j in jobs
        if instant(j.get("observed_at")) and start <= instant(j["observed_at"]) < end
    }
    counts = Counter(
        s.casefold()
        for j in listings.values()
        for s in set(v.casefold() for v in j.get("required_skills") or [])
    )
    skills_list = [
        dict(label=k, count=v, unconfirmed=not contains(" ".join(skills), [k]))
        for k, v in counts.most_common(20)
    ]
    learning_priorities = [
        dict(label=item["label"], count=item["count"], source_count=item["count"])
        for item in sorted(
            (x for x in skills_list if x["unconfirmed"]),
            key=lambda x: (-x["count"], x["label"]),
        )
    ]
    return dict(
        sample=len(listings),
        skills=skills_list,
        learning_priorities=learning_priorities,
        eligible=sum(j.get("eligibility") == "eligible" for j in listings.values()),
        locations=dict(Counter(j.get("location") or "unknown" for j in listings.values())),
        roles=dict(Counter(j["title"] for j in listings.values())),
    )


def install(router, app):
    from app.dashboard.aurora_data import cases, catalogue
    from app.workbench import agenda

    agenda.install(router, app)

    @router.post("/reminders")
    def add(body: Reminder):
        item = event(body)
        with edit(app, body.version) as (local, s, row):
            records = local.setdefault("calendar", {})
            if len(records) >= 500 and item["id"] not in records:
                raise HTTPException(422, "calendar_limit")
            records[item["id"]] = item
            if item["at"] and item["kind"] in {"interview", "deadline", "assessment"}:
                existing = row.data.get("deadlines", [])
                if not any(e["id"] == item["id"] for e in existing):
                    row.data = {
                        **row.data,
                        "deadlines": [
                            *existing,
                            {k: item[k] for k in ("id", "at", "title", "kind")},
                        ],
                    }
        return item

    def records(data):
        existing = {e["id"]: e for e in data.get("deadlines", [])}
        existing.update(data.get("workbench", {}).get("calendar", {}))
        return sorted(existing.values(), key=lambda e: e["at"] or "")

    @router.get("/events.ics")
    def download():
        return Response(
            ical(records(history(app)), clock()),
            media_type="text/calendar",
            headers={"Content-Disposition": "attachment; filename=review.ics"},
        )

    @router.get("/insights")
    def report(days: Literal["1", "7", "30"] = "7"):
        now = clock()
        start = now - timedelta(days=int(days))
        data = history(app)
        with app.state.sessions() as s:
            view = app.state.profiles.read_in(s)
            submitted = [
                r
                for r in cases(s)
                if r.submitted_at and start <= r.submitted_at < now and r.status == "submitted"
            ]
        zone = ZoneInfo(view.timezone if view and view.timezone else "UTC")
        return dict(
            start=start.isoformat(),
            end=now.isoformat(),
            zone=str(zone),
            events=records(data),
            demand=demand(catalogue(app, data), confirmed(view), start, now),
            saved=len(set(data.get("saved", []))),
            submitted=len(submitted),
            by_cv=dict(Counter(str(r.resume_version or "unknown") for r in submitted)),
            mail=None,
        )

    @router.post("/practice/{key}")
    def practice(key: str, body: Revision):
        with edit(app, body.version) as (local, s, row):
            job = job_for(catalogue(app, row.data), key)
            view = app.state.profiles.read_in(s)
            facts = confirmed(view)
            projects = [
                p["text"]
                for p in build(job, facts, "backend")
                if p["kind"] == "project" and p["matched"]
            ][:3]
            topics = job.get("required_skills") or []
            return dict(
                title=job["title"],
                company=job["company"],
                source=job["application_url"],
                base=evidence(view, row.data),
                projects=projects,
                questions=[
                    f"How would you use {t} in this role? Explain a trade-off." for t in topics[:4]
                ]
                + [
                    "Which project best demonstrates your approach? What did you personally verify?"
                ],
                plan=[
                    "Review role requirements and company evidence.",
                    "Practise validation and model evaluation."
                    if "ml" in job["title"].lower()
                    else "Practise data structures and complexity.",
                    "Rehearse project decisions aloud and review unconfirmed requirements.",
                ],
            )
