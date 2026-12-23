"""Read-only counts over member records. The original message starts the response clock."""

import os
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import select

from app.dashboard.ownership import revalidate
from app.models import ApplicationHistory, IncomingCommunication
from app.opportunities.identity import legacy_key
from app.outreach.execution_models import Audit, Operation
from app.repositories.planning import PlanningState
from app.workbench import agenda, job_queue, review
from app.workbench.insights import instant
from app.workbench.planner import fingerprint

KINDS = (
    "discoveries evaluated eligible saved drafts submissions originals "
    "followups accepted bounces human threads interviews offers"
).split()
DIMENSIONS = ("source", "role", "company", "resume", "strategy")
INBOUND = {"bounces", "human", "threads"}


def enabled():
    return agenda.enabled() and os.getenv("CAREERPILOT_REPORTS") == "1"


def window(now, zone, start="", end=""):
    try:
        if not re.fullmatch("[A-Za-z0-9_+/-]{1,64}", zone):
            raise ValueError
        tz = ZoneInfo(zone)
        today = now.astimezone(tz).date()
        first = date.fromisoformat(start) if start else today.replace(day=1)
        last = date.fromisoformat(end) if end else today + timedelta(days=1)
        if not 0 < (last - first).days <= 366:
            raise ValueError

        def midnight(day):
            return datetime.combine(day, datetime.min.time(), tzinfo=tz).astimezone(UTC)

        return midnight(first), midnight(last)
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        raise HTTPException(422, "check_local_dates") from None


def summarize(rows, start, end, cutoff, coverage, *, catalogue_counts=None):
    records = {}
    for r in rows:
        at = instant(r.get("at"))
        if at and at <= cutoff and r["kind"] in KINDS:
            records.setdefault((r["kind"], r["id"]), (at, r))
    events = sorted(records.values(), key=lambda pair: pair[0])
    selected = [r for at, r in events if start <= at < end and r["kind"] != "threads"]
    # A conversation can have replies in more than one reporting period.
    touched = {}
    for r in selected:
        if r["kind"] == "human":
            touched.setdefault(r["thread"], dict(r, id=r["thread"], kind="threads"))
    selected.extend(touched.values())
    selected.sort(key=lambda r: r["at"])
    submitted = {r["thread"]: instant(r["at"]) for r in selected if r["kind"] == "submissions"}
    outcomes = {k: set() for k in ("interviews", "offers")}
    origins = {r["thread"]: instant(r["at"]) for r in selected if r["kind"] == "originals"}
    first = {}
    period = {}
    meetings = set()
    bounced = set()
    for at, r in events:
        t = r.get("thread")
        if t in submitted and at >= submitted[t] and r["kind"] in outcomes:
            outcomes[r["kind"]].add(t)
        if t not in origins or at < origins[t]:
            continue
        if r["kind"] == "human":
            first.setdefault(t, (at - origins[t]).total_seconds() / 3600)
            if at < end:
                period[t] = first[t]
        if r["kind"] == "interviews":
            meetings.add(t)
        if r["kind"] == "bounces":
            bounced.add(t)
    counts = Counter(r["kind"] for r in selected)
    if catalogue_counts:
        for (kind, at), count in catalogue_counts.items():
            if start <= at < end and at <= cutoff:
                counts[kind] += count
    observed = len(first)
    full = coverage == "complete"
    hours = sorted(first.values())

    return dict(
        counts={k: counts[k] if full or counts[k] or k not in INBOUND else None for k in KINDS},
        coverage=coverage,
        periodHours=median(period.values()) if period else None,
        applications=dict(submitted=len(submitted), **{k: len(ids) for k, ids in outcomes.items()}),
        cohort=dict(
            originals=len(origins),
            responders=observed if observed or full else None,
            rate=observed / len(origins) if full and origins else None,
            medianHours=median(hours) if full and hours else None,
            hours=hours,
            interviews=len(meetings),
            pending=len(origins.keys() - first.keys() - bounced) if full else None,
        ),
        rows=selected,
        late=[
            r
            for at, r in events
            if (r.get("thread") in origins or r.get("thread") in submitted)
            and at >= end
            and r["kind"] in {"human", "interviews", "bounces", "offers"}
        ],
    )


def catalogue_events(jobs, simulation, index, missing):
    """Apply identity and simulation policy once for both summaries and drill-down."""
    for j in jobs:
        if not simulation and (
            j.get("synthetic") or j.get("is_fixture") or j.get("board") == "synthetic"
        ):
            continue
        key = legacy_key(j)
        if key in index:
            continue
        index[key] = j
        yield "discoveries", key, j.get("observed_at"), j
        if j.get("eligibility") not in {"eligible", "ineligible"}:
            missing["evaluation unavailable"] += 1
        else:
            for kind in ["evaluated"] + (["eligible"] if j["eligibility"] == "eligible" else []):
                yield kind, key, j.get("evaluated_at") or j.get("observed_at"), j


def gather(app, s, data, jobs, now, simulation, *, catalogue_counts=None):
    from app.dashboard.aurora_data import cases

    local = data.get("workbench", {})
    index = {}
    rows = []
    missing = Counter()

    def add(kind, identity, at, *, job=None, thread="", link="/discover", **attrs):
        observed = instant(at)
        if not observed:
            missing[kind] += 1
            return
        item = job or {}
        meta = dict(company=item.get("company"), role=item.get("title"), source=item.get("source"))
        meta.update(attrs)
        rows.append(
            dict(
                id=fingerprint([kind, identity]),
                kind=kind,
                at=observed.isoformat(),
                thread=thread,
                link=link,
                **{k: str(meta.get(k) or "unknown")[:120] for k in DIMENSIONS},
            )
        )

    for kind, key, raw, job in catalogue_events(jobs, simulation, index, missing):
        if catalogue_counts is None:
            add(kind, key, raw, job=job)
        elif (at := instant(raw)) is not None:
            # Indexed by legacy key above. No cohort or thread can use these events.
            catalogue_counts[kind, at] += 1
        else:
            missing[kind] += 1
    for e in data.get("events", []):
        if e.get("action") == "save" and e.get("key") in index:
            add("saved", e["key"], e.get("at"), job=index[e["key"]], link="/saved")
    applications = {
        r.id: r
        for r in cases(s)
        if r.submitted_at and r.kind == "real_opportunity_local_preparation"
    }
    stages = defaultdict(list)
    if applications:
        for h in s.scalars(
            select(ApplicationHistory)
            .where(ApplicationHistory.application_id.in_(applications))
            .order_by(ApplicationHistory.version)
        ):
            stages[h.application_id].append(h)
    supported = {}
    for key, a in applications.items():
        evidence = stages[key]
        reported = next(
            (h for h in evidence if h.to_status == "submitted" and h.action == "assisted_report"),
            None,
        )
        if not reported or (not simulation and reported.result.get("details", {}).get("simulated")):
            continue
        supported[key] = a
        attrs = dict(
            job=index.get(a.job_key),
            role=a.title,
            company=a.company,
            resume=a.resume_version,
            link="/applications",
            strategy="application",
            thread=fingerprint(["application", key]),
        )
        add("submissions", key, a.submitted_at.isoformat(), **attrs)
        for h in evidence:
            if h.to_status == "offer" and h.version > reported.version:
                add("offers", key, h.occurred_at.isoformat(), **attrs)

    if simulation:
        from app.workbench import automations, occurrences, recipe

        if recipe.enabled():
            for rid in automations.read(s).get("runs", {}):
                run = occurrences.fetch(s, rid).data
                if "draft" in run["steps"]:
                    for key, d in run.get("items", {}).items():
                        if d.get("status") == "review":
                            add(
                                "drafts",
                                key,
                                d.get("at"),
                                job=index.get(d.get("roleKey")),
                                company=d.get("company"),
                                role=d.get("title"),
                                link="/automations",
                                strategy="unsent rehearsal",
                            )
    drafts = review.reviews(local)
    bindings = {}
    for key, d in drafts.items():
        if (
            d.get("simulation") or (d.get("recipient") or "").endswith(".invalid")
        ) and not simulation:
            continue
        link = "/outreach?key=" + key
        if d.get("operationId") and d["kind"] == "enquiry":
            bindings[d["operationId"]] = d
        if not d.get("accepted") and d.get("status") not in {"cancelled", "sent"}:
            add("drafts", key, d.get("at"), job=index.get(d["roleKey"]), link=link)
    ledgers = {}
    coverage = []
    checked = []
    pending = 0
    if bindings:
        ops = list(s.scalars(select(Operation)))
        audit = {
            r.operation_id: r.data["at"]
            for r in s.scalars(select(Audit))
            if r.data.get("kind") in {"gmail_acceptance_verified", "manual_acceptance_reconciled"}
        }
        for op in ops:
            if op.id not in bindings:
                continue
            d = bindings[op.id]
            if op.status != "accepted":
                pending += 1
                continue
            payload = op.data
            if (
                payload["approval"]["package_sha256"] != d.get("packageHash")
                or not (payload.get("receipt") or {}).get("acceptance_verified")
                or op.id not in audit
            ):
                continue
            role = d["roleKey"]
            attrs = dict(
                job=index.get(role),
                thread=fingerprint(["enquiry", op.id]),
                company=d["company"],
                role=d["title"],
                strategy="company enquiry",
                resume=(d.get("attachment") or {}).get("version"),
                link="/outreach?key=" + d["key"],
            )
            ledgers[op.id] = (op, attrs)
            add("originals", op.id, audit[op.id], **attrs)
            add("accepted", op.id, audit[op.id], **attrs)
            monitor = payload.get("monitoring", {})
            at = instant(monitor.get("checked_at"))
            if at:
                checked.append(at)
            coverage.append(
                "partial"
                if not monitor.get("coverage_complete") or not at
                else "complete"
                if timedelta(0) <= now - at <= timedelta(minutes=5)
                else "stale"
            )
        for op in ops:
            reply = op.data.get("package", {}).get("reply") or {}
            parent = ledgers.get(reply.get("parent_operation_id"))
            if not parent or op.status != "accepted" or op.id not in audit:
                continue
            original, attrs = parent
            if (
                original.account != op.account
                or not (op.data.get("receipt") or {}).get("acceptance_verified")
                or reply.get("thread_id") != original.data["receipt"]["threadId"]
            ):
                continue
            add("followups", op.id, audit[op.id], **attrs)
            add("accepted", op.id, audit[op.id], **attrs)
        for msg in s.scalars(
            select(IncomingCommunication).order_by(IncomingCommunication.received_at)
        ):
            info = msg.classification
            parent = ledgers.get(info.get("operation_id"))
            if not parent:
                continue
            op, attrs = parent
            if msg.account != op.data["package"]["account"] or msg.received_at < instant(
                audit[op.id]
            ):
                continue
            timestamp = msg.received_at.isoformat()
            if info.get("delivery") == "bounced":
                add("bounces", op.id, timestamp, **attrs)
            elif (
                info.get("human") is True
                and msg.thread_id == op.data["receipt"]["threadId"]
                and info.get("category")
                not in {
                    "auto",
                    "manual_review",
                    "unrelated",
                    "delivery_failed",
                    "delivery_delayed",
                    "opt_out",
                }
            ):
                add("human", msg.id, timestamp, **attrs)
                if info["category"] == "offer":
                    add("offers", op.id, timestamp, **attrs)
    for key, v in local.get("agenda", {}).items():
        if v["kind"] != "interview" or v["state"] not in {"confirmed", "rescheduled"}:
            continue
        if not simulation and "record" in v["source"].lower():
            continue
        d = drafts.get(v.get("review"), {})
        parent = ledgers.get(d.get("operationId"))
        if v.get("review") and not parent:
            continue
        attrs = dict(parent[1]) if parent else dict(job=index.get(v.get("role")))
        record = supported.get(v.get("application"))
        if record:
            attrs.update(
                thread=fingerprint(["application", record.id]),
                strategy="application",
                role=record.title,
                company=record.company,
                resume=record.resume_version,
            )
        attrs["link"] = "/calendar?event=" + key
        # Confirmation is observable now even when the appointment lies in the future.
        confirmed = next(
            h for h in [*v.get("history", []), v] if h["state"] in {"confirmed", "rescheduled"}
        )
        add("interviews", key, confirmed.get("received"), **attrs)
    level = (
        "unavailable"
        if not coverage
        else "partial"
        if "partial" in coverage
        else "stale"
        if "stale" in coverage
        else "complete"
    )
    return (
        rows,
        level,
        dict(
            unevaluated=missing.pop("evaluation unavailable", 0),
            undated=dict(missing),
            checked=min(checked).isoformat() if checked else None,
            held=pending,
        ),
    )


def latest(
    app,
    s,
    data,
    view,
    jobs,
    start="",
    end="",
    zone="",
    now=None,
    *,
    snapshot=None,
    totals_only=False,
):
    owner = revalidate()
    now = now or agenda.now_for(app)
    zone = zone or getattr(view, "timezone", None) or "UTC"
    left, right = window(now, zone, start, end)
    lab = getattr(app.state, "report_lab", None)
    if lab is not None:
        from app.workbench.simulation import Rehearsal

        agenda.require(type(lab) is Rehearsal)
        lab.verify(s, owner)
    if snapshot is None:
        snapshot = {}
    marker = (owner, id(s), id(data), id(jobs), now, lab is not None, totals_only)
    if marker not in snapshot:
        counts = Counter() if totals_only else None
        snapshot[marker] = (
            gather(app, s, data, jobs, now, lab is not None, catalogue_counts=counts),
            counts,
        )
    (rows, coverage, observed), counts = snapshot[marker]
    status = observed.copy()
    result = summarize(rows, left, right, now, coverage, catalogue_counts=counts)
    tasks = job_queue.read(s, job_queue.owner(app))["tasks"].values()
    states = Counter(t["status"] for t in tasks)
    status.update(
        pending=states["working"] + states["queued"],
        held=status["held"] + states["held"],
        last=max(
            (t["finished"] for t in tasks if t["status"] == "done" and t.get("finished")),
            default=None,
        ),
    )
    revalidate(owner)
    tz = ZoneInfo(zone)
    return dict(
        **result,
        status=status,
        zone=zone,
        start=left.astimezone(tz).date().isoformat(),
        end=right.astimezone(tz).date().isoformat(),
        cutoff=now.isoformat(),
        simulation=lab is not None,
    )


def brief(result):
    return {k: v for k, v in result.items() if k not in {"rows", "groups", "late"}}


def answer(r):
    c = r["cohort"]
    pct = f"{c['rate']:.1%}" if c["rate"] is not None else "not available"

    def value(v):
        return "unknown" if v is None else v

    return (
        f"{'Simulation' if r['simulation'] else 'Local records'} · "
        f"{r['start']} to {r['end']} exclusive, {r['zone']}. "
        f"{value(c['responders'])} / {c['originals']} enquiry threads replied ({pct}). "
        f"{r['counts']['submissions']} supported applications, "
        f"{r['applications']['interviews']} with an interview and "
        f"{r['applications']['offers']} with an offer. "
        f"{r['counts']['interviews']} confirmed interviews, "
        f"{c['interviews']} linked to this enquiry cohort. "
        f"Median first response {value(c['medianHours'])} hours. "
        f"Coverage {r['coverage']}. Observed through {r['cutoff']}."
    )


def digest(app, s, row, run, plan):
    from app.dashboard.aurora_data import activity, cases, catalogue

    view = app.state.profiles.read_in(s)
    now = agenda.now_for(app)
    zone = ZoneInfo(getattr(view, "timezone", None) or "UTC")
    today = now.astimezone(zone).date()
    days = 7 if "analytics" in plan.steps else 1
    jobs = catalogue(app, row.data, s)
    snapshot = {}
    period = latest(
        app,
        s,
        row.data,
        view,
        jobs,
        (today - timedelta(days=days - 1)).isoformat(),
        (today + timedelta(days=1)).isoformat(),
        now=now,
        snapshot=snapshot,
        totals_only=True,
    )
    current = agenda.project(activity(row.data, cases(s), now, zone), row.data, jobs, now, zone)
    events = [
        e
        for e in current["events"]
        if e["day"] <= (today + timedelta(days=7)).isoformat()
        and (not e["at"] or instant(e["at"]) >= now)
    ]
    run["review"] = dict(
        days=days,
        month=brief(
            latest(app, s, row.data, view, jobs, now=now, snapshot=snapshot, totals_only=True)
        ),
        period=brief(period),
        pending=len(current["actions"]),
        upcoming=len(events),
        urgent=sum(1 for v in events if v["today"]),
        unresolved=sum(
            1 for v in current["agenda"]["entries"] if v["open"] and v["precision"] == "unknown"
        ),
        links=[dict(id=v["id"], kind=v["kind"], day=v["day"]) for v in events[:8]],
        actions=[v["id"] for v in current["actions"][:8]],
        dates=[v["day"] for v in events[:8]],
        changes=[v["kind"] for v in period["rows"][-10:]],
    )
    if "analytics" in plan.steps:
        run["steps"]["analytics"] = "done"
        run["digest"] = dict(id=fingerprint([run["id"], "analytics"]), shortlist=[], events={})


def install(router, app):
    from app.dashboard.aurora_data import catalogue

    def read(start, end, zone, *, totals_only=False):
        if not enabled():
            raise HTTPException(404)
        with app.state.sessions() as s:
            s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            row = s.get(PlanningState, "operator")
            data = row.data if row else {}
            return latest(
                app,
                s,
                data,
                app.state.profiles.read_in(s),
                catalogue(app, data, s),
                start,
                end,
                zone,
                totals_only=totals_only,
            )

    @router.get("/reports")
    def report(start: str = "", end: str = "", zone: str = ""):
        return brief(read(start, end, zone, totals_only=True))

    @router.get("/reports/records")
    def records(
        metric: str,
        start: str = "",
        end: str = "",
        zone: str = "",
        dimension: str = "source",
        page: int = 1,
    ):
        agenda.require(metric in KINDS and dimension in DIMENSIONS and page >= 1)
        r = read(start, end, zone)
        cohort = metric == "originals"
        items = [v for v in r["rows"] if v["kind"] == metric]
        links = defaultdict(list)
        if cohort or metric == "submissions":
            for v in r["rows"] + r["late"]:
                if v["kind"] in {"human", "bounces", "interviews", "offers"} and v.get("thread"):
                    links[v["thread"]].append(dict(kind=v["kind"], at=v["at"], link=v["link"]))
        visible = [
            dict(
                v,
                outcomes=[
                    j
                    for j in links.get(v.get("thread"), [])
                    if instant(j["at"]) >= instant(v["at"])
                ],
            )
            for v in items[(page - 1) * 30 : page * 30]
        ]
        return dict(
            **brief(r),
            total=len(items),
            items=visible,
            groups=Counter(v.get(dimension) or "unknown" for v in items),
        )
