"""Private references to R5 results. No provider, command or dispatch authority."""

import re
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from app.opportunities.identity import identify, legacy_key
from app.opportunities.search import listing_contains, listing_text
from app.workbench import planner, studio
from app.workbench.common import Strict, confirmed
from app.workbench.constraints import Policy, pay_label
from app.workbench.ranking import Spec, active_track

GROUPS = ("matches", "review", "excluded")


class Reference(Strict):
    key: str
    canonical: str
    stamp: str
    hint: int
    company: str
    date: str | None = None


class Search(Strict):
    spec: Spec
    page: int = 1
    origin: str
    previous: Spec | None = None
    profile: int | None = None
    groups: dict[str, list[Reference]]
    totals: dict[str, int]


class Memory(Strict):
    search: Search | None = None
    selected: Reference | None = None
    revision: int | None = None


class Request(Strict):
    action: Literal["search", "compare", "select", "fit", "preview", "verify", "clarify", "other"]
    spec: Spec | None = None
    page: int = Field(1, ge=1, le=10000)
    group: Literal["matches", "review", "excluded"] = "matches"
    index: int | None = Field(None, ge=0, le=4)
    distinct: bool = False
    cv: bool = False
    enquiry: bool = False
    edit: bool = False
    message: str = Field("", max_length=500)


class Records:
    """Never trust an index as identity. Board projections still enforce alias visibility."""

    def __init__(self, app, fetch):
        self.app = app
        self.fetch = fetch
        self.loaded = None
        self.index = None

    def __iter__(self):
        if self.loaded is None:
            self.loaded = self.fetch()
        return iter(self.loaded)

    def __len__(self):
        if self.loaded is None:
            self.loaded = self.fetch()
        return len(self.loaded)

    def locate(self, key, hint=-1):
        base = self.app.state.catalog
        if not getattr(self.app.state, "boards", None) and 0 <= hint < len(base):
            job = base[hint]
            if not job.get("is_fixture") and legacy_key(job) == key:
                return job, hint
        if self.index is None:
            self.index = {legacy_key(j): (j, i) for i, j in enumerate(self)}
        return self.index.get(key, (None, -1))


def reference(job, hint=-1, item=None):
    uid = identify(job) if not item else None
    return Reference(
        key=uid.legacy_key if uid else item["key"],
        canonical=uid.canonical_id if uid else item["canonicalId"],
        stamp=planner.fingerprint(job),
        hint=hint,
        company=job["company"],
        date=str(job.get("observed_at") or job.get("posted_at") or "") or None,
    )


def bind(ref, records):
    job, _ = records.locate(ref.key, ref.hint)
    if not job or identify(job).canonical_id != ref.canonical:
        return None, "That listing is unavailable. Select a current role in Discover."
    if planner.fingerprint(job) != ref.stamp:
        what = "availability" if job.get("closed") or job.get("stale") else "listing evidence"
        return (
            None,
            f"The {what} changed since {ref.date or 'the last check'}."
            " Check freshness and search again.",
        )
    return job, None


def parse(text, memory):
    q = text.casefold().replace("’", "'").strip().rstrip(".?!")
    last = memory.search

    def clarify(why):
        return Request(action="clarify", message=why)

    def change(**fields):
        if not last:
            return clarify("Which search should I narrow? Run a search first.")
        return Request(
            action="search",
            spec=Spec.model_validate({**last.spec.model_dump(), **fields}),
            edit=True,
        )

    if (
        re.search(r"\b(?:remote|hybrid|on-?site)\b.*\b(?:remote|hybrid|on-?site)\b", q)
        and len(set(re.findall(r"\b(?:remote|hybrid|on-?site)\b", q))) > 1
    ):
        return clarify("Which single work mode should I use?")
    if re.fullmatch(r"(?:undo|reset)(?: (?:that|last|the))?(?: filters?| changes?| search)?", q):
        if not last or (q.startswith("undo") and last.previous is None):
            return clarify("There is no filter change to undo. Which search should I use?")
        return Request(
            action="search", spec=last.previous if q.startswith("undo") else Spec(), edit=True
        )
    if q in ("next page", "previous page", "more results"):
        if not last:
            return clarify("Which results? Run a search first.")
        page = last.page + (-1 if "previous" in q else 1)
        if page < 1 or (page - 1) * last.spec.limit >= max(last.totals.values()):
            return clarify("No further results on that page. Which filters should I change?")
        return Request(action="search", spec=last.spec, page=page)
    if "unknown pay" in q or "unknown compensation" in q or "missing pay" in q:
        if not re.search(r"\b(find|internships|recommend)\b", q):
            return change(
                unknown_pay="include"
                if "include" in q
                else "exclude"
                if "exclude" in q
                else "review"
            )
    if q in (
        "only remote ones",
        "only remote",
        "remote ones",
        "just remote ones",
        "remote only",
        "show only remote ones",
    ):
        return change(mode="remote")
    if re.fullmatch(r"(?:require|only|must mention|with) python(?: only)?", q):
        return change(
            required=list(dict.fromkeys([*(last.spec.required if last else []), "python"]))
        )
    if q.startswith(("change the minimum", "raise the minimum", "change minimum")):
        edit = planner.interpret("find " + q)
        if not edit.spec or edit.spec.amount is None:
            return clarify("What currency and pay period should I use?")
        return change(amount=edit.spec.amount, period=edit.spec.period, currency=edit.spec.currency)
    if "redis" in q and any(k in q for k in ("my", "claim", "evidence", "experience")):
        return Request(action="verify")
    if q in ("prepare my application", "prepare an application", "application preparation"):
        return Request(action="fit")
    if "before i can apply" in q or "before applying" in q or "ready to apply" in q:
        return Request(action="fit")
    if q in (
        "find internships",
        "show internships",
        "list internships",
        "find opportunities",
        "show opportunities",
    ):
        return Request(action="search", spec=Spec())
    plan = planner.interpret(q)
    if plan.tool == "conflict":
        return clarify(
            "Please specify one work mode and the currency and period for any minimum pay."
        )
    if plan.tool == "clarify":
        return clarify("Which opportunity should I use? Select just one.")
    if plan.tool == "search":
        return Request(action="search", spec=plan.spec)
    group = (
        "excluded"
        if "excluded" in q
        else "review"
        if "review" in q or "unknown pay" in q
        else "matches"
    )
    positions = [
        i
        for i, s in enumerate(("first", "second", "third", "fourth", "fifth"))
        if re.search(rf"\b{s}\b", q)
    ]
    cv = bool(
        re.search(
            r"\b(prepare|draft|build|make|tailor|preview|generate|write|create)\b.*"
            r"\b(cv|résumé|resume)\b",
            q,
        )
    )
    enquiry = bool(re.search(r"\b(enquir\w*|inquir\w*)\b", q) or ("draft" in q and not cv))
    compare = plan.tool == "compare" or bool(
        re.search(r"compare (?:the )?(?:top|first) (?:two|2)", q)
    )
    if len(positions) > 1 and not (compare and cv and "second" in q):
        return clarify("Which single opportunity do you mean?")
    if "compare" in q and not compare and not positions:
        return clarify("Which roles? Try compare the first two matches.")
    args = dict(
        group=group, distinct=bool(re.search(r"\b(company|companies|employer|employers)\b", q))
    )
    if compare and not (cv or enquiry):
        return Request(action="compare", **args)
    if compare and (cv or enquiry) and "second" not in q:
        return clarify("Which single role should the preview use?")
    if (
        positions
        or cv
        or enquiry
        or re.search(
            r"\b(eligib\w*|missing|gaps?|fit|details|this role|that one|why this|"
            r"why excluded|readiness)\b",
            q,
        )
    ):
        return Request(
            action="preview"
            if cv or enquiry
            else "fit"
            if not positions or "why" in q
            else "select",
            index=positions[-1] if positions else None,
            cv=cv,
            enquiry=enquiry,
            **args,
        )
    return Request(action="other")


def bare_question(q):
    return re.sub(
        r"\b(?:do not|don't|don’t|never) send(?: anything)?\b[.!]?", "", q, flags=re.I
    ).strip()


def source(job, ref, view):
    return dict(
        key=ref.key,
        id=ref.canonical,
        revision=ref.stamp[:12],
        at=ref.date,
        title=job["title"],
        company=job["company"],
        label=job.get("source_label") or job.get("source") or "Local listing",
        profileVersion=getattr(view, "version", None),
        stamp=ref.stamp,
        lead=bool(job.get("aggregator")),
    )


def describe(row, job):
    a = row["assessment"]
    return dict(
        key=row["key"],
        title=row["title"],
        company=row["company"],
        eligibility=a["eligibility"],
        readiness=a["applicationReadiness"],
        pay=a["pay"],
        reasons=row["reasons"][:8],
        codes=[x["code"] for x in a["evidence"]][:32],
        technical=row["technical"],
        preference=a["preferenceFit"]["settings"],
        projects=len(row["projects"]),
        priority=row["priority"],
        python=listing_contains(listing_text(job), "Python"),
    )


def search(request, memory, records, view, now, turn, answer, reply, *, contacts=None):
    q = request.spec
    info = {}
    records.index = {}
    result = planner.rank(
        records,
        q,
        confirmed(view),
        now,
        contacts,
        view=view,
        track=active_track(view),
        details=info,
        references=records.index,
        offset=(request.page - 1) * q.limit,
    )
    old = memory.search
    state = Search(
        origin=turn,
        profile=getattr(view, "version", None),
        page=request.page,
        spec=q,
        previous=(old.spec if request.edit else old.previous if old.spec == q else None)
        if old
        else None,
        totals=info["totals"],
        groups={},
    )
    memory.search = state
    memory.selected = None
    answer.update(aurora_context=None, context_id=None, groups={}, sources=[])
    for group, items in result.items():
        state.groups[group] = []
        answer["groups"][group] = []
        for item in items:
            job, hint = records.locate(item["key"])
            ref = reference(job, hint, item)
            state.groups[group].append(ref)
            answer["sources"].append(source(job, ref, view))
            answer["groups"][group].append(describe(item, job))
    applied = q.model_dump(exclude_defaults=True)
    if q.amount is not None:
        applied.update(currency=q.currency, period=q.period)
    applied.update(unknown_pay=q.unknown_pay, unknowns=q.unknowns)
    answer.update(filters=applied, totals=state.totals, page=state.page, origin=turn)
    text = (
        "Catalogue results in order."
        if result["matches"]
        else "No matching opportunities. Try changing a filter or reset filters."
    )
    text += " Filters applied — " + ", ".join(f"{k} = {v}" for k, v in applied.items())
    notes = list(dict.fromkeys(reason for j in result["review"] for reason in j["reasons"]))
    if notes:
        text += ". Review — " + ", ".join(notes[:8])
    return reply(
        text,
        "Recommendation",
        [[j["title"], j["company"], j["assessment"]["location"]] for j in result["matches"]],
        "R5 listing evidence",
    )


def references(state, req):
    if not state:
        return []
    group = state.groups[req.group]
    if req.distinct:
        from app.campaigns.prospects import normalized_company

        by_company = {}
        for ref in group:
            by_company.setdefault(normalized_company(ref.company), ref)
        return list(by_company.values())
    return group


def check_target(ref, records):
    job, error = bind(ref, records)
    if error:
        raise HTTPException(409, "role_changed")
    return job


def context(job, ref, answer):
    answer.update(
        aurora_context=dict(kind="role", key=ref.key, label=job["title"] + " · " + job["company"]),
        context_id=job["application_url"],
        local_role_stamp=ref.stamp,
    )


def preview(job, ref, view, now, req, overview, answer, reply):
    from app.dashboard.aurora_assistant import enquiry_preview

    facts = confirmed(view)
    d = Policy(Spec(), facts, view, active_track(view), now, None).assess(job, listing_text(job))
    if (
        job.get("closed")
        or job.get("stale")
        or job.get("link_status") in {"removed", "closed"}
        or d.blocked
    ):
        return reply(
            "Check listing freshness and eligibility first. " + " ".join(d.blocked), "Blocked"
        )
    if job.get("aggregator") or job.get("source") == "freehire":
        return reply(
            "Unverified lead. Verify the employer and route in Discover first.",
            "Blocked",
        )
    lines = []
    rows = []
    if req.cv:
        items = studio.build(job, facts, "backend")
        lines.append(
            "CV preview for "
            + job["company"]
            + ". "
            + (
                "Select evidence in Review desk to export."
                if items
                else "Confirm profile evidence first."
            )
        )
        rows = [
            [v["kind"], v["text"][:500]]
            for v in items
            if v["kind"]
            in {"skill", "education", "project", "graduation_year", "experience", "achievement"}
        ][:10]
    if req.enquiry:
        result = enquiry_preview(job, overview, reply, start_date=True)
        lines.append(result["text"])
        if "aurora_draft" in result:
            answer["aurora_draft"] = result["aurora_draft"]
        elif not req.cv:
            return result
    answer["binding"] = planner.fingerprint(
        [
            ref.stamp,
            getattr(view, "version", None),
            rows,
            answer.get("aurora_draft"),
            overview.get("activeResume"),
        ]
    )
    return reply(
        "\n".join(lines),
        "Draft" if req.enquiry else "Recommendation",
        rows,
        "Confirmed profile and listing · preview only",
    )


def respond(
    req,
    memory,
    records,
    job,
    view,
    now,
    turn,
    answer,
    reply,
    overview,
    *,
    resolve_only=False,
    contacts=None,
):
    last = memory.search
    revision = getattr(view, "version", None)
    if req.action == "search":
        if len(records) > 10000:
            return reply("Refine this search in Discover.")
        return search(req, memory, records, view, now, turn, answer, reply, contacts=contacts)
    if req.action == "clarify":
        return reply(req.message, "Clarification")
    if req.action == "other":
        return None
    if (
        last
        and last.profile != revision
        and (req.action == "compare" or req.index is not None or not job)
    ):
        return reply(
            "Your profile changed. Repeat the search before choosing a role.", "Clarification"
        )
    if req.action == "verify" and memory.selected and not job:
        selected, error = bind(memory.selected, records)
        if error:
            return reply(error, "Clarification")
        context(selected, memory.selected, answer)
        answer["sources"] = [source(selected, memory.selected, view)]
    if req.action == "verify":
        redis = [f for f in confirmed(view) if f.kind == "skill" and f.value.casefold() == "redis"]
        answer["profileEvidence"] = [
            dict(id=f.id, label=f.value, source=f.source, status=f.status) for f in redis
        ][:5]
        msg = (
            "Redis is a confirmed profile skill. That alone does not establish experience."
            if redis
            else "I have no confirmed evidence of Redis experience. "
            "A listing requirement cannot establish your experience. "
            "I cannot substantiate that claim."
        )
        return reply(msg, source="Confirmed profile · " + str(revision or "not configured"))
    refs = references(last, req)
    if req.action == "compare":
        if len(refs) < 2:
            return reply(
                "Which two results? Run a search with at least two matches first.", "Clarification"
            )
        rows = []
        overlap = []
        answer["sources"] = []
        for ref in refs[:2]:
            item, error = bind(ref, records)
            if error:
                return reply(error, "Clarification")
            answer["sources"].append(source(item, ref, view))
            projects = [
                v
                for v in studio.build(item, confirmed(view), "backend")
                if v["kind"] == "project" and v["matched"]
            ]
            terms = sorted({s for v in projects for s in v["matched"]})
            overlap.append(len(terms))
            rows.append(
                [
                    item["company"],
                    item["title"],
                    item.get("work_mode"),
                    pay_label(item),
                    "Project terms · " + (", ".join(terms[:10]) or "No overlap established"),
                ]
            )
        reason = (
            "Neither has stronger project evidence."
            if overlap[0] == overlap[1]
            else rows[overlap.index(max(overlap))][0] + " has more overlapping project terms."
        )
        return reply(
            "First two results in your last search. "
            + reason
            + " This is inferred from confirmed project wording.",
            "Recommendation",
            rows,
            "Listing and project evidence",
        )
    ref = None
    if req.index is not None:
        if req.index >= len(refs):
            return reply("Which available result do you mean? Run a search first.", "Clarification")
        ref = refs[req.index]
        if job and legacy_key(job) != ref.key:
            return reply(
                "Which role? Clear the selected context before choosing another result.",
                "Clarification",
            )
    elif job:
        key = legacy_key(job)
        prior = [memory.selected, *refs]
        ref = next((f for f in prior if f and f.key == key), None)
        if not ref:
            _, hint = records.locate(key)
            ref = reference(job, hint)
    elif req.action != "preview" and memory.selected:
        ref = memory.selected
    if not ref:
        return reply(
            "Select an opportunity or specify a position in the last search.", "Clarification"
        )
    job, error = bind(ref, records)
    if error:
        return reply(error, "Clarification")
    if memory.revision != revision and memory.selected and ref.key == memory.selected.key:
        return reply(
            "Your profile changed. Repeat the search before preparing a new preview.",
            "Clarification",
        )
    memory.selected = ref
    memory.revision = revision
    context(job, ref, answer)
    answer["sources"] = [source(job, ref, view)]
    facts = confirmed(view)
    answer["profileEvidence"] = [
        dict(id=f.id, label=f.value[:100], source=f.source, status=f.status)
        for f in facts
        if f.kind in ("skill", "project")
    ][:15]
    if req.action == "preview":
        if last and any(ref.key == x.key for x in last.groups["excluded"]):
            return reply("This role is excluded. Review the search evidence first.", "Blocked")
        if resolve_only:
            return reply("Selected " + job["title"] + " · " + job["company"])
        return preview(job, ref, view, now, req, overview, answer, reply)
    skill_rows = [f.value.casefold() for f in facts if f.kind == "skill"]
    gaps = [v for v in job.get("required_skills", []) if v.casefold() not in skill_rows]
    policy = Policy(
        last.spec if last and any(ref.key == x.key for x in refs) else Spec(),
        facts,
        view,
        active_track(view),
        now,
        None,
    )
    decision = policy.assess(job, listing_text(job))
    text = "Missing confirmed evidence · " + (", ".join(gaps) or "No recorded skill gaps") + ". "
    text += " ".join(decision.blocked + decision.held)
    if not job.get("start_date"):
        text += " Start date unknown."
    text += (
        " Verify availability, route and application requirements. No application was submitted."
    )
    return reply(
        text,
        "Information",
        [[e["reason"], e["value"], e["source"]] for e in decision.evidence[:14]],
        "Current listing and confirmed profile",
    )


def finish(memory, answer):
    state = memory.search
    if state:
        answer["local_selection"] = [[r.key, r.stamp] for r in state.groups["matches"]]
        answer["selection_ids"] = [r.canonical for r in state.groups["matches"]]
        answer["selection_revision"] = state.profile
        answer["origin"] = state.origin
        answer["page"] = state.page
        answer["totals"] = state.totals
        answer["filters"] = state.spec.model_dump(exclude_defaults=True) | dict(
            unknown_pay=state.spec.unknown_pay, unknowns=state.spec.unknowns
        )
        if state.spec.amount is not None:
            answer["filters"].update(currency=state.spec.currency, period=state.spec.period)
    answer["profileVersion"] = (
        memory.revision if memory.selected else state.profile if state else None
    )
