"""Private planning projection. Source messages never gain application or RSVP authority."""

import os
import re
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import Field

from app.assistant.notifications import classify
from app.dashboard.ownership import revalidate
from app.opportunities.identity import legacy_key
from app.workbench.common import Revision, clock, edit
from app.workbench.insights import ical, instant
from app.workbench.planner import fingerprint

STAMP = r"\b\d{4}-\d\d-\d\d(?:[T ]\d{2}:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)?)?\b"
LIVE = {"confirmed", "rescheduled", "personal", "due"}


def enabled():
    return os.getenv("CAREERPILOT_AGENDA") == "1"


def now_for(app):
    return getattr(app.state, "agenda_clock", clock)() if enabled() else clock()


def require(ok, reason="reload_agenda"):
    if not ok:
        raise HTTPException(409, reason)


def parse_time(value, zone, kind):
    unresolved = dict(precision="unknown", at=None, date=None, originalZone=zone or "Unspecified")
    try:
        if len(value) == 10 and kind != "interview":
            return dict(
                precision="date",
                at=None,
                date=date.fromisoformat(value).isoformat(),
                originalZone="Date only",
            )
        if not re.fullmatch(STAMP, value) or len(value) <= 10:
            return unresolved
        dt = datetime.fromisoformat(value)
        if dt.tzinfo:
            zone = str(dt.tzinfo)
        else:
            tz = ZoneInfo(zone)
            options = {dt.replace(tzinfo=tz, fold=i).astimezone(UTC) for i in (0, 1)}
            valid = [v for v in options if v.astimezone(tz).replace(tzinfo=None) == dt]
            if len(valid) != 1:
                return unresolved
            dt = valid[0]
        return dict(
            precision="instant", at=dt.astimezone(UTC).isoformat(), date=None, originalZone=zone
        )
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        return unresolved


def append(book, item):
    key = item["id"]
    old = book.get(key, {})
    past = old.get("history", [])
    if old:
        past = [*past, {k: v for k, v in old.items() if k != "history"}]
    book[key] = dict(item, revision=old.get("revision", 0) + 1, history=past[-40:])
    return key


def receive(
    local,
    thread,
    message,
    received,
    text,
    *,
    role="",
    application="",
    review="",
    source="Recruiter",
    category="interview",
    round_id="",
):
    """Internal only. Caller has already verified sender, operation and workspace."""
    moment = instant(received)
    if not moment or not thread or not message:
        return None
    found = classify(
        dict(id=message, thread_id=thread, received_at=received, category=category, body=text)
    )
    kind = {
        "assessment_deadline": "assessment",
        "availability_request": "availability",
        "application_deadline": "deadline",
        "recruiter_question": "document",
    }.get(found["kind"], "interview")
    if re.search(r"\b(?:availability|available|slots?)\b", text, re.I):
        kind = "availability"
    elif re.search(
        r"\b(?:documents?|transcript|résumé|resume|certificate)\b", text, re.I
    ) and not re.search("interview", text, re.I):
        kind = "document"
    elif re.search("assessment", text, re.I):
        kind = "assessment"
    elif re.search("deadline", text, re.I) and "interview" not in text.lower():
        kind = "deadline"
    elif kind == "interview" and not re.search(r"interview|meeting|round", text, re.I):
        return None
    number = re.search(r"\bround\s*#?\s*(\d{1,3})\b", text, re.I)
    rnd = round_id or (number[1] if number else "")
    book = local.setdefault("agenda", {})
    ref = fingerprint([thread, message])
    series = fingerprint([thread, role, application, kind])
    matches = [v for v in book.values() if v.get("series") == series]
    if any(ref in v.get("sources", []) for v in matches):
        return None
    action = found["kind"]
    if action == "interview_invitation" and re.search(
        r"\bround\s*#?\d+ (?:is )?confirmed\b", text, re.I
    ):
        action = "confirmed_meeting"
    if not rnd and kind != "interview":
        rnd = message
    if not rnd and len(matches) == 1 and action in {"reschedule", "cancellation"}:
        rnd = matches[0]["round"]
    if not rnd and matches:
        rnd = message
    key = fingerprint([series, rnd or "unassigned"])
    old = book.get(key, {})
    if old and instant(old["received"]) > moment:
        return key
    values = re.findall(STAMP, text)
    value = values[0] if len(values) == 1 else (found["confirmed_at"] or "" if not values else "")
    parsed = parse_time(value, "", kind)
    status = {
        "cancellation": "cancelled",
        "reschedule": "rescheduled",
        "confirmed_meeting": "confirmed",
    }.get(action, "invitation" if kind == "interview" else "due")
    if not number and not round_id and matches and not old:
        status = "proposed"
    if old and old["state"] == "cancelled" and status != "cancelled":
        status = "proposed"
    if status == "cancelled" and old:
        parsed = {k: old[k] for k in parsed}
    elif status != "cancelled" and (
        not value
        or parsed["precision"] == "unknown"
        or re.search(r"propos|could we|would you|not confirmed|\?", text, re.I)
        or (old and old["received"] == moment.isoformat())
    ):
        status = "proposed"
    if status == "confirmed" and old and old.get("at") and old["at"] != parsed["at"]:
        status = "proposed"
    item = dict(
        id=key,
        title=kind.title() + (" · Round " + number[1] if number else ""),
        kind=kind,
        state=status,
        source=source,
        series=series,
        round=rnd or "unassigned",
        ref=ref,
        sources=[*old.get("sources", []), ref][-40:],
        received=moment.isoformat(),
        role=role,
        application=application,
        review=review,
        offset=old.get("offset", 60 if kind == "interview" else None),
        **parsed,
    )
    return append(book, item)


def from_mail(row, item, parent, msg, result):
    if not enabled() or not result["human"]:
        return
    local = deepcopy(row.data.get("workbench", {}))
    before = deepcopy(local.get("agenda", {}))
    receive(
        local,
        parent.id,
        msg.id,
        msg.received_at,
        msg.body,
        role=item["roleKey"],
        review=item["key"],
        source="Outreach · recorded",
        category=result["category"],
    )
    if before != local.get("agenda", {}):
        row.data = {**row.data, "workbench": local}
        row.version += 1


def records(data, jobs):
    local = data.get("workbench", {})
    book = {}
    for v in [*data.get("deadlines", []), *local.get("calendar", {}).values()]:
        if not v.get("id"):
            continue
        book[v["id"]] = dict(
            id=v["id"],
            title=v["title"],
            kind=v["kind"],
            state="personal",
            source="Local reminder",
            revision=0,
            history=[],
            **parse_time(v.get("at") or "", "", v["kind"]),
        )
    for job in jobs:
        due = job.get("deadline") or job.get("application_deadline")
        if not due:
            continue
        role = legacy_key(job)
        key = fingerprint(["deadline", role])
        book[key] = dict(
            id=key,
            title=job["title"] + " · " + job["company"],
            kind="deadline",
            state="due",
            role=role,
            source="Opportunity",
            ref=fingerprint([role, due]),
            revision=0,
            history=[],
            **parse_time(str(due), "", "deadline"),
        )
    book.update(deepcopy(local.get("agenda", {})))
    return book


def project(agenda, data, jobs, now, zone):
    local = data.get("workbench", {})
    today = now.astimezone(zone).date().isoformat()
    entries = []
    events = []
    actions = agenda["actions"]
    for v in records(data, jobs).values():
        at = instant(v.get("at"))
        day = at.astimezone(zone).date().isoformat() if at else v.get("date")
        active = v["state"] in LIVE and bool(day)
        pending = (
            v["state"] != "cancelled"
            and not v.get("done")
            and not v.get("ack")
            and (not active or v["kind"] in ("availability", "document", "review"))
            and (instant(v.get("snooze")) or now) <= now
        )
        v.update(
            day=day,
            local=at.astimezone(zone).strftime("%Y-%m-%d %H:%M")
            if at
            else day or "Time unresolved",
            open=pending,
            reminder=None,
        )
        if active and at and v.get("offset") is not None and not v.get("done"):
            reminder = at - timedelta(minutes=v["offset"])
            v["reminder"] = reminder.astimezone(zone).strftime("%Y-%m-%d %H:%M")
        if pending:
            actions.append(
                dict(
                    id="agenda-" + v["id"],
                    title=v["title"],
                    company=v["source"],
                    kind="confirmation",
                )
            )
        if (
            active
            and day >= today
            and v["kind"] in ("deadline", "assessment", "interview")
            and not v.get("done")
        ):
            events.append(
                dict(
                    id=v["id"],
                    title=v["title"],
                    kind=v["kind"],
                    today=day == today,
                    at=v["at"] or "",
                    day=day,
                    local=v["local"],
                    state=v["state"],
                )
            )
        entries.append(v)
    agenda["events"] = sorted(events, key=lambda v: v["local"])
    due = [v for v in events if v["today"]]
    agenda["counts"].update(
        interviews=sum(v["kind"] == "interview" for v in due),
        assessments=sum(v["kind"] == "assessment" for v in due),
        deadlines=sum(v["kind"] == "deadline" for v in due),
        scheduled=len(due),
        outstanding=len(actions),
    )
    stamps = [
        instant(d.get("timeline", {}).get("checked"))
        for d in local.get("drafts", {}).values()
        if d.get("accepted")
    ]
    coverage = (
        "Unavailable"
        if not stamps
        else "Stale or incomplete"
        if any(not t or not timedelta(0) <= now - t <= timedelta(minutes=5) for t in stamps)
        else "Checked linked threads only"
    )
    from app.workbench import preparation

    agenda["agenda"] = dict(
        preparation=preparation.enabled(),
        entries=sorted(entries, key=lambda v: v["local"]),
        coverage=coverage,
        today=today,
    )
    return agenda


class Change(Revision):
    action: Literal[
        "add", "correct", "confirm", "acknowledge", "snooze", "complete", "remind", "cancel"
    ]
    id: str = Field("", max_length=128)
    revision: int = Field(0, ge=0)
    title: str = Field("", max_length=120)
    kind: Literal["interview", "assessment", "deadline", "document", "availability", "review"] = (
        "review"
    )
    value: str = Field("", max_length=45)
    zone: str = Field("", max_length=64, pattern=r"^[A-Za-z0-9_+/-]*$")
    minutes: int = Field(60, ge=0, le=10080)


def change(book, all_items, cmd, now):
    if cmd.action == "add":
        require(cmd.title and not cmd.id, "title_required")
        key = fingerprint(["personal", cmd.kind, cmd.title, cmd.value, cmd.zone])
        if key in book:
            return key
        require(len(book) < 2000)
        return append(
            book,
            dict(
                id=key,
                title=cmd.title,
                kind=cmd.kind,
                source="Personal",
                state="personal",
                received=now.isoformat(),
                offset=cmd.minutes,
                **parse_time(cmd.value, cmd.zone, cmd.kind),
            ),
        )
    v = deepcopy(all_items.get(cmd.id))
    require(v and v["revision"] == cmd.revision and v["state"] != "cancelled")
    if cmd.action == "correct":
        parsed = parse_time(cmd.value, cmd.zone, v["kind"])
        require(parsed["precision"] != "unknown", "explicit_zone_or_offset_required")
        v.update(**parsed, state="personal", ack=False, corrected=True)
    elif cmd.action == "confirm":
        require(v["precision"] != "unknown")
        v.update(ack=True, checked=True)
    elif cmd.action == "acknowledge":
        v["ack"] = True
    elif cmd.action == "complete":
        v["done"] = True
    elif cmd.action == "cancel":
        require(v["state"] == "personal")
        v["state"] = "cancelled"
    elif cmd.action == "snooze":
        v["snooze"] = (now + timedelta(minutes=cmd.minutes)).isoformat()
    else:
        require(v["at"] and v["state"] in LIVE)
        v["offset"] = cmd.minutes
    v["edited"] = now.isoformat()
    return append(book, v)


def export(item, now):
    require(
        item and item["state"] in LIVE | {"cancelled"} and (item.get("at") or item.get("date")),
        "resolve_time_first",
    )
    title = item["title"]
    if re.search(r"https?:|www\.|[/\\]|@|[\x00-\x09\x0b-\x1f]", title, re.I):
        title = item["kind"].title()
    return ical([{**item, "title": title}], now, selected=True)


def install(router, app):
    from app.dashboard.aurora_data import catalogue
    from app.workbench import preparation, reporting
    from app.workbench.common import history

    reporting.install(router, app)
    preparation.install(router, app)

    def guard():
        if not enabled():
            raise HTTPException(404)
        return revalidate()

    @router.get("/agenda")
    def read_agenda():
        from app.dashboard.aurora_data import activity, cases
        from app.repositories.planning import PlanningState

        owner = guard()
        with app.state.sessions() as s:
            view = app.state.profiles.read_in(s)
            zone = ZoneInfo((view.timezone if view else None) or "UTC")
            now = now_for(app)
            row = s.get(PlanningState, "operator")
            data = row.data if row else {}
            result = project(
                activity(data, cases(s), now, zone), data, catalogue(app, data, s), now, zone
            )
            revalidate(owner)
            return dict(**result, timezone=zone.key, version=row.version if row else 1)

    @router.get("/agenda/{uid}/selection")
    def selection(uid: str, revision: int):
        return {"ics": download(uid, revision).body.decode()}

    @router.post("/agenda")
    def update(body: Change):
        owner = guard()
        with edit(app, body.version) as (local, s, row):
            key = change(
                local.setdefault("agenda", {}),
                records(row.data, catalogue(app, row.data, s)),
                body,
                now_for(app),
            )
            revalidate(owner)
        return dict(id=key)

    @router.get("/agenda/{uid}/event.ics")
    def download(uid: str, revision: int):
        owner = guard()
        data = history(app)
        item = records(data, catalogue(app, data)).get(uid)
        require(item and revision == item["revision"])
        content = export({**item, "id": fingerprint([owner, uid])}, now_for(app))
        revalidate(owner)
        return Response(
            content,
            media_type="text/calendar",
            headers={
                "Content-Disposition": "attachment; filename=careerpilot-"
                + fingerprint(uid)[:16]
                + ".ics",
                "Cache-Control": "private, no-store",
            },
        )
