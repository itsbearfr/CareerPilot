"""Deterministic role-specific layouts from reviewed facts. No provider transport."""

import re
from copy import deepcopy
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from app.opportunities.search import listing_text
from app.repositories.planning import state
from app.workbench import dialogue, library
from app.workbench.common import Strict, clock, confirmed, history
from app.workbench.constraints import Policy
from app.workbench.drafts import evidence
from app.workbench.planner import fingerprint
from app.workbench.ranking import Spec, active_track, tokens
from app.workbench.studio import TEMPLATES

PRESETS = {
    **TEMPLATES,
    "ai": "ai nlp pdf language extraction evaluation retrieval summarizer processing",
    "backend": "backend api endpoints sql indexes database server",
}
GROUPS = {
    "full_name": "Contact",
    "contact_email": "Contact",
    "github": "Contact",
    "portfolio": "Contact",
    "education": "Education",
    "graduation_year": "Education",
    "skill": "Skills",
    "project": "Projects",
    "experience": "Experience",
    "achievement": "Achievements",
    "certification": "Certifications",
}


class Choice(Strict):
    id: str = Field(max_length=90)
    action: Literal["accept", "reject", "edit", "omit"]
    text: str = Field("", max_length=3000)


class Draft(Strict):
    key: str = Field("", max_length=120)
    pasted: str = Field("", max_length=12000)
    turn: str | None = Field(None, max_length=80)
    preset: Literal["ai", "backend", "ml", "data"] = "ai"
    binding: str = Field("", max_length=64)
    choices: list[Choice] = Field(default_factory=list, max_length=500)
    action: Literal["open", "check", "save", "restore", "reopen"] = "open"
    previous: str = Field("", max_length=64)
    hint: int = Field(-1, ge=-1)


def require(value, code="draft_changed"):
    if not value:
        raise HTTPException(409, code)


def requirements(job):
    result = {}
    for category, field in (("required", "required_skills"), ("preferred", "preferred_skills")):
        for term in job.get(field) or []:
            result.setdefault(term.casefold(), (category, term, field))
    for sentence in re.split(r"[\n.;]", job.get("description") or ""):
        if not sentence.strip():
            continue
        m = re.match(
            r"(?i)^\s*(required|preferred|must have|nice to have|unclear)\s*:\s*(.+)", sentence
        )
        kind = "unclear"
        if m:
            kind = {"must have": "required", "nice to have": "preferred"}.get(
                m[1].lower(), m[1].lower()
            )
        for term in re.split(r",|\s+and\s+", m[2]) if m else [sentence]:
            term = term.strip()
            if term:
                result.setdefault(term.casefold(), (kind, term, "description"))
    return list(result.values())[:60]


def affirmative(text):
    return not re.search(
        r"(?i)\b(no|not|never|without|didn.t|planned|considered|might|"
        r"possibly|uncertain|may|only observed)\b",
        text,
    )


def period(text):
    return text if text.endswith((".", "?", "!")) else text + "."


def variants(action, metric=None):
    base = action.strip()
    if not affirmative(base):
        return [base]
    # Remove the first-person subject only from a known verb. Preserve objects and qualifiers.
    line = re.sub(
        r"^I (implemented|built|added|evaluated|designed|tested|"
        r"developed|created|wrote|analyzed)\b",
        lambda m: m[1].capitalize(),
        base,
    )
    if metric:
        line = line.rstrip(".") + ". As a result, " + metric[0].lower() + metric[1:]
    suggestion = period(line)
    return list(dict.fromkeys([base, suggestion, "My contribution — " + suggestion]))


def candidates(job, facts, notes, preset):
    needs = requirements(job)
    important = set(tokens(" ".join(t for kind, t, _ in needs if kind == "required")))
    explicit = set(tokens(" ".join(t for kind, t, _ in needs if kind != "unclear")))
    target = set(tokens(job["title"] + " " + (job.get("description") or "")))
    focus = set(tokens(PRESETS[preset]))
    rows = []
    seen = set()
    for f in facts:
        if f.kind not in GROUPS:
            continue
        meta = notes.get(f.id, {})
        project = f.project
        group = GROUPS[f.kind]
        title = f.value
        scope = meta.get("scope") or (project.domain if project else None)
        qualifiers = " · ".join(filter(None, [scope, meta.get("dates")]))
        if qualifiers:
            title += " · " + qualifiers
        parts = []
        if project:
            action = project.contributions
            if action:
                linked = (meta.get("metric") or {}).get("linked")
                measure = (
                    project.metrics[0]
                    if linked and affirmative(action) and len(project.metrics) == 1
                    else None
                )
                parts.append(("contribution", variants(action, measure)))
                if project.responsibilities:
                    parts.append(("responsibilities", [project.responsibilities]))
                if project.technologies:
                    parts.append(
                        ("technology", ["Tools used — " + ", ".join(project.technologies)])
                    )
                parts.extend(("achievement", [a]) for a in project.achievements)
                parts.extend(
                    ("measurement", [m, period(m)]) for m in project.metrics if m != measure
                )
                if measure:
                    parts[0][1][0] = period(action) + " " + period(measure)
            if project.description and action and project.description != action:
                parts.append(("description", ["Project context — " + project.description]))
            for url in [*project.links, project.github] if action else []:
                if url:
                    parts.append(("link", [str(url)]))
        # Project names, team tools and third-party descriptions are never skill evidence.
        if f.kind == "project" and not parts:
            continue
        if not parts:
            parts = [("fact", [title])]
        group_rows = []
        for index, (field, options) in enumerate(parts):
            line = options[0]
            marker = (f.id if project else group, line.casefold())
            if marker in seen:
                continue
            seen.add(marker)
            relevant = (
                field in ("contribution", "technology", "responsibilities") or f.kind == "skill"
            )
            terms = (
                set(tokens(project.contributions if field == "contribution" else line))
                if relevant and affirmative(line)
                else set()
            )
            matches = [t for kind, t, _ in needs if kind != "unclear" and set(tokens(t)) <= terms]
            score = (
                6 * len(terms & important)
                + 3 * len(terms & explicit)
                + len(terms & target)
                + len(terms & focus)
            )
            reason = (
                ", ".join(matches)
                or ", ".join(sorted(terms & target))
                or "No direct requirement match"
            )
            group_rows.append(
                dict(
                    id=f.id + "." + str(index),
                    fact=f.id,
                    field=f.kind if f.kind == "full_name" else field,
                    section=group,
                    project=title if project else "",
                    source=f.reference or f.source,
                    original=line,
                    suggestion=options[min(len(options) - 1, 1)],
                    options=options,
                    reason=reason,
                    score=score,
                )
            )
        high = max((r["score"] for r in group_rows), default=0)
        for row in group_rows:
            row["priority"] = high
        rows.extend(group_rows)
    for i, row in enumerate(rows):
        row["position"] = i
    order = list(dict.fromkeys(GROUPS.values()))
    return sorted(
        rows,
        key=lambda r: (
            order.index(r["section"]),
            -r["priority"],
            r["project"],
            -r["score"],
            r["position"],
        ),
    )


def defaults(rows):
    return [
        Choice(id=r["id"], action="omit" if r["project"] and not r["priority"] else "reject")
        for r in rows
    ]


def compose(rows, choices):
    lookup = {r["id"]: r for r in rows}
    if len(choices) != len(lookup) or {c.id for c in choices} != set(lookup):
        raise HTTPException(422, "select_each_fact_once")
    blocks = []
    used = set()
    last = None
    for choice in choices:
        row = lookup[choice.id]
        if choice.action == "omit":
            if choice.text:
                raise HTTPException(422, "omit_text_forbidden")
            continue
        text = {"accept": row["suggestion"], "reject": row["original"], "edit": choice.text}[
            choice.action
        ]
        if text not in row["options"] or (choice.action != "edit" and choice.text):
            raise HTTPException(422, "unsupported_wording")
        section, project = row["section"], row["project"]
        if (section, project) != last:
            if (section, project) in used or (
                last and section != last[0] and any(g == section for g, _ in used)
            ):
                raise HTTPException(422, "keep_project_and_section_together")
            used.add((section, project))
            if section != "Contact" and (not last or section != last[0]):
                blocks.append(dict(style="heading", text=section))
            if project:
                blocks.append(dict(style="project", text=project))
            last = (section, project)
        blocks.append(
            dict(
                style="name" if row["field"] == "full_name" else "bullet" if project else "line",
                text=text,
            )
        )
    return blocks


def coverage(job, rows, choices):
    selected = {c.id for c in choices if c.action != "omit"}
    results = []
    for level, term, where in requirements(job):
        required = set(tokens(term))
        strong = []
        partial = []
        conflict = []
        for r in rows:
            if r["section"] != "Skills" and r["field"] not in (
                "contribution",
                "technology",
                "responsibilities",
            ):
                continue
            words = set(tokens(r["original"]))
            if not required & words:
                continue
            if required <= words and not affirmative(r["original"]):
                conflict.append(r)
            elif required <= words and level != "unclear":
                strong.append(r)
            else:
                partial.append(r)
        support = conflict or strong or partial
        status = (
            "conflicting"
            if conflict
            else "supported"
            if strong
            else "partial"
            if partial
            else "missing"
        )
        covered = status == "supported" and any(r["id"] in selected for r in strong)
        results.append(
            dict(
                term=term,
                level=level,
                status=status,
                covered=covered,
                source=where,
                facts=[r["fact"] for r in support],
                detail=[r["source"] + " · " + r["original"] for r in support],
                question=""
                if covered
                else "Include the matching fact?"
                if status == "supported"
                else f"What did you personally do involving {term}, and on which project?",
            )
        )
    return results


def resolve(app, s, data, req, view):
    from app.dashboard.aurora_data import catalogue

    require(bool(req.key) != bool(req.pasted), "choose_one_target")
    if req.pasted:
        require(not req.turn)
        return dict(
            title="Pasted description",
            company="Local only",
            description=req.pasted,
            required_skills=[],
            source="manual",
        ), -1
    records = dialogue.Records(app, lambda: catalogue(app, data, s))
    job, hint = records.locate(req.key, req.hint)
    require(
        job
        and not job.get("closed")
        and not job.get("stale")
        and job.get("link_status") not in ("closed", "removed"),
        "role_unavailable",
    )
    if req.turn:
        turn = next(
            (v for v in data.get("assistant", {}).get("chat", []) if v.get("id") == req.turn), {}
        )
        a = turn.get("answer", {})
        require(
            a.get("mode") == "aurora_local"
            and a.get("binding")
            and (a.get("aurora_context") or {}).get("key") == req.key
            and a.get("local_role_stamp") == fingerprint(job)
            and a.get("profileVersion") == view.version,
            "assistant_selection_changed",
        )
    return job, hint


def assess(job, view, facts):
    if job.get("source") == "manual":
        return dict(eligibility="unverified", fit=[], readiness="unverified", evidence=[])
    d = Policy(Spec(), facts, view, active_track(view), clock(), None).assess(
        job, listing_text(job)
    )
    skills = {f.value.casefold() for f in facts if f.kind == "skill"}
    return dict(
        eligibility="conflict" if d.blocked else "uncertain" if d.uncertain else "passes filters",
        fit=[t for t in job.get("required_skills") or [] if t.casefold() in skills],
        readiness="unverified lead" if job.get("aggregator") else "review required",
        evidence=d.evidence,
        holds=d.blocked + d.held,
    )


def plan(app, s, data, req, view):
    require(view and view.onboarding.origin != "demo", "create_profile")
    job, hint = resolve(app, s, data, req, view)
    facts = confirmed(view)
    notes = data.get("workbench", {}).get("studioNotes", {})
    base = evidence(view, data)
    rows = candidates(job, facts, notes, req.preset)
    binding = fingerprint(
        [
            "studio-v1",
            req.key,
            req.preset,
            fingerprint(job),
            base,
            view.version,
            view.revision,
            rows,
        ]
    )
    if req.action != "open":
        require(binding == req.binding, "role_or_facts_changed")
    choices = req.choices if req.action != "open" else defaults(rows)
    blocks = compose(rows, choices)
    return dict(
        key=req.key,
        pasted=req.pasted,
        preset=req.preset,
        turn=req.turn,
        hint=hint,
        role=job["title"] + " · " + job["company"],
        jobRevision=fingerprint(job),
        profileVersion=view.version,
        revision=view.revision,
        base=base,
        rows=rows,
        binding=binding,
        choices=[c.model_dump() for c in choices],
        blocks=blocks,
        coverage=coverage(job, rows, choices),
        assessment=assess(job, view, facts),
    )


def saved(local, uid):
    item = next((v for v in local.get("studioVersions", []) if v["id"] == uid), None)
    require(
        item and item["id"] == fingerprint([item["number"], item["request"], item["page"]]),
        "unknown_version",
    )
    return item


def validated(app, s, data, item, view):
    page = plan(app, s, data, Draft(**item["request"]), view)
    require(page["blocks"] == item["page"]["blocks"])
    return page


def install(router, app):
    from app.workbench.studio_advice import install as install_advice

    path = "/studio/draft"
    install_advice(router, app, path)

    @router.get(path)
    def versions():
        library.enabled()
        return [
            dict(
                id=t["id"],
                number=t["number"],
                role=t["page"]["role"],
                revision=t["page"]["revision"],
                preset=t["page"]["preset"],
            )
            for t in history(app).get("workbench", {}).get("studioVersions", [])
        ]

    @router.post(path)
    def draft(req: Draft):
        library.enabled()
        with app.state.sessions.begin() as s:
            row = state(s)
            data = row.data
            local = deepcopy(data.get("workbench", {}))
            app.state.profiles.lock(s)
            view = app.state.profiles.read_in(s)
            previous = saved(local, req.previous) if req.previous else None
            if req.action in ("reopen", "restore"):
                require(previous)
                if req.action == "reopen":
                    try:
                        validated(app, s, data, previous, view)
                    except HTTPException:
                        return dict(previous, stale=True)
                    return dict(previous, stale=False)
                req = Draft(**previous["request"]).model_copy(update={"previous": previous["id"]})
            page = plan(app, s, data, req, view)
            if req.action != "save":
                return page
            require(page["blocks"], "empty_selection")
            versions = local.setdefault("studioVersions", [])
            require(
                len(versions) < 100
                and (not previous or previous["page"]["binding"] == page["binding"])
            )
            number = len(versions) + 1
            args = req.model_dump()
            args["hint"] = page["hint"]
            uid = fingerprint([number, args, page])
            item = dict(id=uid, number=number, request=args, page=page)
            versions.append(item)
            row.data = {**data, "workbench": local}
            row.version += 1
            return item
