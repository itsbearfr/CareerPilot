"""One R5 pass, then company gates before truncation. No preview writes."""

from datetime import datetime, timedelta

from app.campaigns.prospects import normalized_company
from app.dashboard.aurora_data import catalogue
from app.repositories.planning import PlanningState
from app.workbench import review
from app.workbench.common import confirmed
from app.workbench.planner import fingerprint
from app.workbench.ranking import active_track, rank
from app.workbench.recipe import blocked


def ledger(s):
    row = s.get(PlanningState, "automation-history")
    return row.data if row else {}


def company_gate(history, company, now, since):
    # Only scoped trusted imports can supply a complete interval or an alias.
    aliases = history.get("aliases", {})
    key = aliases.get(company, company)
    entry = history.get("companies", {}).get(key, {})
    for hold in ("opt_out", "suppressed", "uncertain", "duplicate"):
        if entry.get(hold):
            return key, "held", hold.replace("_", " ")
    if not since:
        return key, None, None
    try:
        if any(
            e["kind"] in {"verified_sent", "delivered", "reply"}
            and since <= datetime.fromisoformat(e["at"]) <= now
            and aliases.get(e["company"], e["company"]) == key
            for e in entry.get("events", [])
        ):
            return key, "excluded", "Recently contacted (company or verified alias)"
        if (
            entry.get("complete") is True
            and datetime.fromisoformat(entry["from"]) <= since
            and datetime.fromisoformat(entry["until"]) >= now
        ):
            return key, None, None
    except (ValueError, TypeError, KeyError):
        pass
    return key, "held", "Missing or partial company contact history"


def inspect_item(app, s, data, view, plan, history, now, job, hint, key):
    since = now - timedelta(days=plan.spec.lookback) if plan.spec.lookback else None
    company, bucket, reason = company_gate(history, normalized_company(job["company"]), now, since)
    item = None
    if not bucket and "cv" in plan.steps and not confirmed(view):
        return company, "held", "No confirmed CV facts", None
    if not bucket and "draft" in plan.steps:
        if not review.enabled():
            return company, "held", "Outreach unavailable", None
        if job.get("route") != "email" or job.get("accepts_enquiries") is not True:
            return company, "held", "No verified company enquiry route", None
        item = review.render(
            app, s, data, view, review.Review(key=key, version=1), selected=(job, hint), instant=now
        )
        holds = [h for h in item["holds"] if not h.startswith("Draft only.")]
        if holds or not item["body"] or item["simulation"] or item["kind"] != "enquiry":
            return company, "held", " ".join(holds) or "Review separately", None
    return company, bucket, reason, item


def select_items(app, s, row, plan, now):
    data = row.data
    if plan.steps == ["analytics"] and not blocked("analytics"):
        counts = dict(selected=0, beyond=0, held=0, review=0, excluded=0)
        info = dict(
            counts=counts,
            raw={},
            samples={k: [] for k in counts},
            rows=0,
            duplicates=0,
            cutoff=None,
            profile=None,
            observed="",
            coverage=0,
        )
        return info, [], fingerprint([row.version, "analytics"])
    jobs = catalogue(app, data, s)
    view = app.state.profiles.read_in(s)
    history = ledger(s)
    refs = {}
    spec = plan.spec.model_copy(
        update=dict(
            lookback=0,
            limit=max(1, len(jobs)),
            after=(now.date() - timedelta(days=7)).isoformat() if plan.recent else None,
        )
    )
    buckets = rank(
        jobs, spec, confirmed(view), now, track=active_track(view), view=view, references=refs
    )
    raw = {k: len(v) for k, v in buckets.items()}
    counts = dict(selected=0, beyond=0, held=0, review=0, excluded=0)
    samples = {k: [] for k in counts}
    selected = []
    seen = set()
    evidence = []

    def record(group, hit, reason):
        counts[group] += 1
        if len(samples[group]) < 20:
            samples[group].append(
                dict(key=hit["key"], title=hit["title"], company=hit["company"], reason=reason)
            )

    for k in ("review", "excluded"):
        for hit in buckets[k]:
            record(k, hit, ", ".join(hit["reasons"]))
    for hit in buckets["matches"]:
        key = hit["key"]
        job, hint = refs[key]
        company, group, reason, item = inspect_item(
            app, s, data, view, plan, history, now, job, hint, key
        )
        proof = item["proof"]["stamp"] if item else None
        extra = {}
        if unavailable := blocked(plan.steps[-1]):
            group, reason = "held", unavailable
        elif plan.steps[-1] == "interview" and not group:
            from app.workbench import preparation

            rounds = preparation.eligible(data, key)
            pack = None
            if len(rounds) == 1:
                e = rounds[0]
                uid = fingerprint([key, e["id"]])
                pack = data.get("workbench", {}).get("packs", {}).get(uid)
            if not pack:
                group, reason = "held", "Review one confirmed round and CV choice first"
            else:
                extra = dict(roundRevision=e["revision"], packVersion=pack["version"])
        evidence.append((key, group, reason, proof))
        if group:
            record(group, hit, reason)
        elif company in seen:
            record("held", hit, "Duplicate company")
        else:
            seen.add(company)
            if len(selected) >= plan.capacity:
                record("beyond", hit, "Outside limit")
            else:
                record("selected", hit, "Ready for local review")
                selected.append(
                    dict(
                        key=key,
                        company=company,
                        listing=fingerprint(job),
                        hint=hint,
                        route=proof,
                        **extra,
                    )
                )
    profile = getattr(view, "version", None)
    since = now - timedelta(days=plan.spec.lookback) if plan.spec.lookback else None
    info = dict(
        counts=counts,
        samples=samples,
        raw=raw,
        rows=len(jobs),
        duplicates=len(jobs) - len(refs),
        cutoff=since.isoformat() if since else None,
        profile=profile,
        observed=max((str(j.get("observed_at") or "") for j in jobs), default=""),
        coverage=sum(v.get("complete") is True for v in history.get("companies", {}).values()),
    )
    return (
        info,
        selected,
        fingerprint([profile, row.version, jobs, history, evidence, review.enabled()]),
    )
