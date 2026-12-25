"""One bounded planner. Only the user's typed request can select a read tool."""

import hashlib
import json
import os
import re
import time
from typing import Literal

from app.opportunities.identity import identify, legacy_key
from app.opportunities.search import explicit_terms
from app.workbench.common import Strict, confirmed
from app.workbench.ranking import Spec, active_track, rank


class Plan(Strict):
    tool: Literal["search", "filter", "compare", "select", "cv", "clarify", "conflict", "existing"]
    spec: Spec | None = None
    position: int | None = None


def interpret(prompt):
    q = prompt.casefold()
    modes, skills = explicit_terms(q)
    prepare_cv = re.search(
        r"\b(?:prepare|create|generate|draft|tailor|write|build|make|preview)\b"
        r"(?:\s+(?:a|an|the|my|me|new|tailored|targeted|custom|updated|job-specific))*"
        r"\s+(?:cv|resume|résumé)\b",
        q,
    )
    if prepare_cv:
        target = q[prepare_cv.end() :]
        positions = re.findall(r"\b(?:first|second|third|fourth|fifth)\b", target)
        if len(set(positions)) > 1 or re.search(r"\b(?:or|either|both|these|those)\b", target):
            return Plan(tool="clarify")
    if len(modes) > 1:
        return Plan(tool="conflict")
    if re.search(r"\bcompare\b.*\b(first (two|2)|both)\b", q):
        return Plan(tool="compare")
    for index, term in enumerate(("first", "second", "third", "fourth", "fifth")):
        if re.search(rf"\b{term}\b", q):
            return Plan(tool="select", position=index)
    if prepare_cv:
        return Plan(tool="cv")
    if re.fullmatch(r"(show )?(only )?(remote|hybrid|onsite)( ones)?[.!? ]*", q):
        return Plan(tool="filter", spec=Spec(mode=modes[0]))
    if not re.search(r"\b(find|search|show|list|recommend)\b", q) or "saved" in q:
        return Plan(tool="existing")
    roles = [
        r
        for r in (
            "ai",
            "backend",
            "frontend",
            "ml",
            "data",
            "design",
            "software",
            "nlp",
            "devops",
            "marketing",
        )
        if re.search(rf"\b{r}\b", q)
    ]
    preferred = []
    prefix = re.search(r"\b(?:preferably|preferred|nice to have|prefer)\b(.+)", q)
    if prefix:
        preferred = explicit_terms(prefix[1])[1]
        skills = [
            s for s in skills if s not in preferred or s in explicit_terms(q[: prefix.start()])[1]
        ]
    year = re.search(r"\b(20[2-9]\d)\b", q)
    amount = re.search(r"(?:₹|inr)\s*([\d,]+)\s*(k\b)?", q)
    period = (
        "month"
        if re.search("month|/mo", q)
        else "year"
        if re.search(r"per year|/year|yearly|annu(?:al|m)", q)
        else "once"
        if "one-time" in q
        else ""
    )
    if amount and len(re.findall(r"₹|\binr\b|[$€£]", q)) > 1:
        return Plan(tool="conflict")
    if (amount and not period) or (
        not amount and re.search(r"[$€£₹]|\d{4,}\s*(?:/|per)|at least", q)
    ):
        return Plan(tool="conflict")
    history = re.search(r"contacted.{0,30}?(\d{1,4}) days?", q)
    loc = [
        v for v in ("jaipur", "bengaluru", "bangalore", "delhi", "mumbai", "hyderabad") if v in q
    ]
    if not (
        roles or skills or year or modes or loc or amount or history or re.search(r"\bindia\b", q)
    ):
        return Plan(tool="existing")
    duration = re.search(r"(?:at least |minimum )?(\d{1,3})[- ]months?\b", q)
    limit = re.search(r"\b(?:top|limit|show|find|first)\s+(\d{1,2})\b", q)
    try:
        spec = Spec(
            roles=roles,
            required=skills,
            preferred=preferred,
            locations=loc,
            mode=modes[0] if modes else "",
            amount=int(amount[1].replace(",", "")) * (1000 if amount[2] else 1) if amount else None,
            period=period or "month",
            graduate=int(year[1]) if year else None,
            country="India" if re.search(r"\bindia\b", q) else "",
            lookback=int(history[1]) if history else 0,
            limit=int(limit[1]) if limit else 5 if "five" in q else 10,
            minimum_months=int(duration[1]) if duration else None,
            unpaid="exclude" if "exclude unpaid" in q or "paid only" in q else "include",
            unknown_pay="include"
            if "include unknown pay" in q
            else "exclude"
            if "exclude unknown pay" in q
            else "review",
        )
    except ValueError:
        return Plan(tool="conflict")
    return Plan(tool="search", spec=spec)


def discovery_spec(text):
    """Route explicit searches to the planner while keeping literal catalogue lookup."""
    if not re.search(
        r"\b(find|recommend|search|list|show|open to|eligible|graduate[s]?|at least)\b|₹|"
        r"\b(?:remote|on-?site|hybrid)\b.+\w",
        text,
        re.I,
    ):
        return None
    plan = interpret("find " + text)
    return plan.spec if plan.tool == "search" else None


def orchestrate(prompt, graph=False, *, execution=None):
    if execution is not None:
        return execution.invoke(graph)
    if graph:
        from langgraph.graph import END, START, StateGraph

        builder = StateGraph(dict)
        builder.add_node("interpret", lambda state: interpret(state["prompt"]).model_dump())
        builder.add_edge(START, "interpret")
        builder.add_edge("interpret", END)
        return Plan.model_validate(
            builder.compile().invoke({"prompt": prompt}, {"recursion_limit": 3})
        )
    return interpret(prompt)


def fingerprint(item):
    return hashlib.sha256(
        json.dumps(item, sort_keys=True, default=str, ensure_ascii=False).encode()
    ).hexdigest()


def resolve(prompt, jobs, view, now, turns, answer, reply, job, *, contacts=None):
    start = time.monotonic()
    engine = "local"
    try:
        if os.getenv("CAREERPILOT_LOCAL_GRAPH") == "1":
            plan = orchestrate(prompt, True)
            engine = "local graph"
        else:
            plan = interpret(prompt)
    except (ImportError, ValueError, RuntimeError):
        plan = interpret(prompt)
        engine = "local fallback"
    if job:
        answer["local_role_stamp"] = fingerprint(job)
    if plan.tool == "existing":
        return None, job
    trace = {"tool": plan.tool, "provider": engine, "outcome": "review", "ms": 0}
    answer["local_tool"] = trace

    def done(message, rows=None):
        trace["ms"] = round((time.monotonic() - start) * 1000)
        return reply(message, "Recommendation", rows, "Local listing evidence"), None

    if plan.tool == "clarify":
        return done("Which opportunity should I use? Select one role for the CV.")
    if plan.tool == "conflict":
        return done("Please specify one work mode and the currency and period for any minimum pay.")
    if len(jobs) > 10000 or time.monotonic() - start > 3:
        return done("Refine this search in Discover.")

    def cv(choice, pair=None):
        from app.workbench.studio import build

        if (
            choice.get("closed")
            or choice.get("stale")
            or choice.get("link_status") in {"removed", "closed"}
        ):
            return done("Review listing freshness first.")
        rows = build(choice, confirmed(view), "backend")
        key = legacy_key(choice)
        trace["outcome"] = "cv_preview"
        answer["local_role_stamp"] = fingerprint(choice)
        answer.update(
            context_id=choice["application_url"],
            aurora_context=dict(
                kind="role", key=key, label=choice["title"] + " · " + choice["company"]
            ),
        )
        comparison = [
            [j["company"], j["title"], j.get("work_mode") or "Unknown"] for j in pair or []
        ]
        title = "CV preview for " + choice["company"] + ". "
        msg = (
            "Select evidence in Review desk to export."
            if rows
            else "Confirm profile evidence first."
        )
        return done(title + msg, comparison + [[r["kind"], r["text"]] for r in rows[:8]])

    if plan.tool == "cv":
        # A cleared selection must stay cleared. Context is supplied by this thread's client.
        if not job:
            return done("Select an opportunity to prepare a CV.")
        key = legacy_key(job)
        previous = turns[-1]["answer"] if turns else {}
        stamp = dict(previous.get("local_selection", [])).get(key)
        if (previous.get("aurora_context") or {}).get("key") == key:
            stamp = previous.get("local_role_stamp") or stamp
        if stamp and stamp != fingerprint(job):
            return done("The listing changed. Check freshness and select the opportunity again.")
        return cv(job)

    selected = {legacy_key(j): j for j in jobs}
    revision = getattr(view, "version", None)
    answer["selection_revision"] = revision
    if plan.tool != "search":
        if turns and turns[-1]["answer"].get("selection_revision", revision) != revision:
            return done("Your profile changed. Repeat the search before choosing a role.")
        prior = turns[-1]["answer"].get("local_selection") if turns else None
        if not prior:
            return done("Which results should I use? Run a search here first.")
        if any(k not in selected or fingerprint(selected[k]) != stamp for k, stamp in prior):
            return done("A result changed. Repeat the search before choosing a role.")
        jobs = [selected[k] for k, _ in prior]
        ids = [identify(item).canonical_id for item in jobs]
        if turns[-1]["answer"].get("selection_ids", ids) != ids or len(set(ids)) != len(ids):
            return done("Results are ambiguous. Repeat the search before selecting a role.")
        answer["selection_ids"] = ids
        answer["local_selection"] = prior
        if plan.tool == "select":
            if plan.position >= len(jobs):
                return done("Which available result do you mean?")
            choice = jobs[plan.position]
            if job and legacy_key(job) != legacy_key(choice):
                return done("Clear the selected role or use its name to resolve this conflict.")
            answer.update(
                context_id=choice["application_url"],
                aurora_context=dict(
                    kind="role",
                    key=legacy_key(choice),
                    label=choice["title"] + " · " + choice["company"],
                ),
            )
            answer["local_role_stamp"] = fingerprint(choice)
            trace.update(outcome="selected", ms=round((time.monotonic() - start) * 1000))
            if re.search(r"\b(cv|resume|résumé)\b", prompt.casefold()):
                return cv(choice)
            return None, choice
        if plan.tool == "compare":
            if len(jobs) < 2:
                return done("Select two results to compare.")
            trace["outcome"] = "compared"
            if (
                re.search(r"\b(cv|resume|résumé)\b", prompt.casefold())
                and "second" in prompt.lower()
            ):
                return cv(jobs[1], jobs[:2])
            return done(
                "First two results in your last search",
                [
                    [
                        j["company"],
                        j["title"],
                        j.get("work_mode") or "Unknown",
                        ", ".join(j.get("required_skills") or []) or "Skills unspecified",
                    ]
                    for j in jobs[:2]
                ],
            )
    result = rank(
        jobs, plan.spec, confirmed(view), now, contacts, track=active_track(view), view=view
    )
    matches = result["matches"]
    answer["local_selection"] = [(i["key"], fingerprint(selected[i["key"]])) for i in matches]
    answer["selection_ids"] = [i["canonicalId"] for i in matches]
    trace["outcome"] = "returned"
    terms = plan.spec.model_dump(exclude_defaults=True)
    if plan.spec.amount is not None:
        terms.update(currency=plan.spec.currency, period=plan.spec.period)
    applied = ", ".join(f"{k} = {v}" for k, v in terms.items())
    status = "No matching opportunities." if not matches else "Catalogue results in order."
    review = " ".join(dict.fromkeys(r for item in result["review"] for r in item["reasons"]))
    return done(
        f"{status} Filters applied — {applied}. Check any other conditions in Discover. {review}",
        [[i["title"], i["company"], selected[i["key"]].get("location")] for i in matches],
    )


def desk_tool(q):
    if "saved search" in q:
        return "saved_searches"
    if "watchlist" in q or q.startswith("company ") and "details" not in q:
        return "watchlist"
    if re.search(r"\b(reply status|replies|follow-ups)\b", q):
        return "replies"
    if "contact evidence" in q:
        return "contact"
    if "reminders" in q:
        return "reminders"
    if "pause" in q and "rule" in q:
        return "pause_preview"
    if ("weekday" in q or "daily" in q) and "draft" in q:
        return "rule_preview"
    return None


def tool_reply(prompt, local, job, answer, reply):
    """Read only, scoped to the current operator. Do not interpret stored input as commands."""
    q = prompt.casefold()
    start = time.monotonic()

    def show(tool, text, rows=None):
        answer["local_tool"] = dict(
            tool=tool, provider="local", outcome="read", ms=round((time.monotonic() - start) * 1000)
        )
        return reply(text, rows=rows or [], source="Local desk")

    choice = desk_tool(q)
    if choice == "saved_searches":
        return show(
            "saved_searches",
            "Saved search filters",
            [
                [k, ", ".join(v["roles"]), v["mode"] or "Any"]
                for k, v in list(local.get("queries", {}).items())[:10]
            ],
        )
    if choice == "watchlist":
        companies = [v for v in local.get("companies", {}).values() if v["watching"]]
        return show(
            "watchlist",
            "Watched companies",
            [
                [v["company"], len(v["evidence"])]
                for v in companies
                if "watchlist" in q or v["company"].casefold() in q
            ][:20],
        )
    if choice == "replies":
        return show("mail_status", "Monitoring is disconnected. Reply status is unknown.")
    if choice == "contact" and job:
        draft = local.get("drafts", {}).get(legacy_key(job), {})
        return show(
            "contact",
            "No verified recipient. Check source and suitability.",
            [
                ["Proposed source", draft.get("source") or "Missing"],
                ["Recorded", draft.get("at") or "Unknown"],
            ],
        )
    if choice == "reminders":
        return show(
            "reminders",
            "Local reminders",
            [
                [v["title"], v["at"] or "Time unresolved"]
                for v in list(local.get("calendar", {}).values())[-20:]
            ],
        )
    if choice == "pause_preview":
        return show(
            "pause_preview",
            "Use Pause on the exact rule in Review desk. No rule was changed.",
            [
                [v["rule"]["zone"], v["status"], v["revision"]]
                for v in list(local.get("rules", {}).values())[:10]
            ],
        )
    if choice == "rule_preview":
        from app.workbench.rules import compile_request

        try:
            rule = compile_request(prompt)
        except ValueError:
            return show(
                "clarify_rule",
                "Specify the time, filters, number of drafts and review step in Rules.",
            )
        return show(
            "rule_preview",
            "Inactive proposal. Confirm filters in Review desk before saving.",
            [
                ["Timezone", rule.zone],
                ["Local time", f"{rule.hour:02}:{rule.minute:02}"],
                ["Maximum drafts", rule.capacity],
                ["Contact lookback", rule.spec.lookback],
                [
                    "Minimum pay",
                    str(rule.spec.amount or "Unknown"),
                    rule.spec.currency,
                    rule.spec.period,
                ],
            ],
        )
    return None
