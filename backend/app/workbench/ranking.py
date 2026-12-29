"""Evidence-based search, separate from the legacy action and matching policies."""

import math
import os
import re
from collections import Counter
from contextlib import contextmanager
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, field_validator, model_validator

from app.campaigns.prospects import normalized_company
from app.intelligence.cross_encoder import approved
from app.opportunities.identity import canonical_id, legacy_key
from app.opportunities.search import (
    fresh,
    listing_text,
    work_mode,
)
from app.profiles.search import contains
from app.workbench.common import Revision, Strict, clock, confirmed, edit
from app.workbench.constraints import POLICY, Policy, pay_label, wanted
from app.workbench.retrieval import rerank, retrieve


class Spec(Strict):
    roles: list[str] = []
    required: list[str] = []
    preferred: list[str] = []
    locations: list[str] = []
    country: str = ""
    graduate: int | None = Field(None, ge=1950, le=2150)
    mode: Literal["", "remote", "hybrid", "onsite"] = ""
    amount: int | None = Field(None, ge=0)
    currency: str = Field("INR", pattern="^[A-Z]{3}$")
    period: Literal["month", "year", "once", "hour"] = "month"
    unknown_pay: Literal["include", "exclude", "review"] = "review"
    paid_only: bool = False
    unpaid: Literal["exclude", "include"] = "include"
    minimum_months: int | None = Field(None, ge=1, le=120)
    employer_type: str = ""
    industry: str = ""
    exclude: list[str] = []
    after: str | None = None
    unknowns: Literal["review", "exclude", "include"] = "review"
    authorization: str = Field("", max_length=90)
    available_from: str | None = None
    available_until: str | None = None

    @field_validator("roles", "preferred", "required", "exclude", "locations")
    @classmethod
    def bounded_terms(cls, v):
        if len(v) > 50 or any(not s or len(s) > 150 for s in v):
            raise ValueError("search_terms")
        return v

    @field_validator("after", "available_from", "available_until")
    @classmethod
    def valid_date(cls, v):
        return date.fromisoformat(v).isoformat() if v else None

    @model_validator(mode="after")
    def span(self):
        if (
            self.available_from
            and self.available_until
            and self.available_from > self.available_until
        ):
            raise ValueError("invalid_availability")
        return self

    lookback: int = Field(0, ge=0, le=3650)
    limit: int = Field(10, ge=1, le=50)
    retrieval: Literal["keyword", "bm25", "minilm", "hybrid", "rrf"] = "keyword"
    rerank_k: int = Field(0, ge=0, le=20)


def tokens(value):
    return re.findall(r"[\w+#]+", value.casefold())


def bm25(documents, query):
    docs = [Counter(tokens(v)) for v in documents]
    avg = sum(c.total() for c in docs) / max(len(docs), 1) or 1
    weights = {
        t: math.log((len(docs) + 1) / (sum(t in c for c in docs) + 0.5))
        for t in sorted(set(tokens(query)))
    }
    return [
        sum(
            w * (2.2 * c[t]) / (c[t] + 1.2 * (0.25 + 0.75 * c.total() / avg))
            for t, w in weights.items()
        )
        for c in docs
    ]


@lru_cache(maxsize=1)
def model():
    from app.intelligence.semantic import LocalEmbeddings

    return LocalEmbeddings()


def available():
    assets = Path(__file__).resolve().parents[3] / "private/models/minilm/manifest.json"
    if os.getenv("CAREERPILOT_LOCAL_MINILM") == "1" and assets.is_file():
        return ["keyword", "bm25", "minilm", "hybrid", "rrf"]
    return ["keyword", "bm25"]


def retrieval(docs, q, method):
    if method == "bm25":
        return bm25(docs, q)
    terms = set(tokens(q))
    scores = [len(terms & set(tokens(d))) for d in docs]
    if method == "keyword" or not docs:
        return scores
    if method not in available() or not q or len(docs) > 300:
        raise HTTPException(422, "local_model_unavailable_or_limit")
    try:
        semantic = list(map(float, model().compare(q, docs)))
        if len(semantic) != len(docs) or not all(math.isfinite(v) for v in semantic):
            raise ValueError("invalid_local_scores")
    except (OSError, ImportError, ValueError, RuntimeError):
        raise HTTPException(503, "model_unavailable_use_keyword") from None
    if method == "minilm":
        return semantic
    return [0.8 * a / max(1, len(terms)) + 0.2 * b for a, b in zip(scores, semantic, strict=True)]


def active_track(view):
    return (view.preferences.track if view else None) or "summer_2027"


def rank(
    jobs,
    spec,
    facts,
    now,
    contacts=None,
    *,
    track="summer_2027",
    view=None,
    offset=0,
    details=None,
    encoder=None,
    references=None,
):
    """Admit first. Ranking changes order only, never the decision or its evidence."""
    policy = Policy(spec, facts, view, track, now, contacts)
    buckets = {"matches": [], "review": [], "excluded": []}
    project_terms = {}
    experience_terms = {}
    for f in facts:
        if f.kind == "project":
            tech = getattr(getattr(f, "project", None), "technologies", [])
            project_terms[f.id] = set(tokens(" ".join([f.value, *tech])))
        elif f.kind == "experience":
            experience_terms[f.id] = set(tokens(f.value))
    skills = " ".join(f.value for f in facts if f.kind == "skill")
    candidates = []
    if references is None:
        unique = {legacy_key(j): j for j in jobs}.items()
    else:
        references.update((legacy_key(j), (j, i)) for i, j in enumerate(jobs))
        unique = ((key, j) for key, (j, _) in references.items())

    # Keep profile data local to this request. Listings commonly share requirements.
    @lru_cache(maxsize=512)
    def supported(skill):
        return contains(skills, [skill])

    for key, j in unique:
        doc = listing_text(j)
        decision = policy.assess(j, doc)
        candidates.append((j, doc, decision, key, canonical_id(j)))
    q = " ".join(spec.roles + spec.preferred + spec.required)
    info = {}
    pool = [(uid, doc) for _, doc, d, _, uid in candidates if d.bucket == "matches"]
    scores = iter(retrieve(pool, q, spec.retrieval, getattr(view, "version", None), info))
    for j, doc, d, key, uid in candidates:
        score = next(scores) if d.bucket == "matches" else 0
        required = j.get("required_skills") or []
        matched = [s for s in required if supported(s)]
        terms = set(tokens(doc)) if (project_terms or experience_terms) else set()
        projects = [uid for uid, values in project_terms.items() if terms & values]
        experiences = [uid for uid, values in experience_terms.items() if terms & values]
        signals = [x for x in spec.preferred if contains(doc, [x])]
        fit = round(len(matched) / len(required), 3) if required else None
        try:
            deadline = j.get("deadline")
            days = (date.fromisoformat(str(deadline)[:10]) - now.date()).days if deadline else None
        except ValueError:
            days = None
        urgency = 0.25 if days is not None and 0 <= days <= 7 else 0
        recent = fresh(j, now)
        priority = round(score + urgency + (fit or 0) + len(signals) + 0.25 * int(recent), 4)
        legacy_veto = any(v["code"].startswith("policy.") for v in d.evidence)
        conflict = any(e["state"] == "conflict" for e in d.evidence)
        eligible = "conflict" if conflict else "uncertain" if d.uncertain else "passes_filters"
        source = j.get("source")
        lead = bool(j.get("aggregator") or source == "freehire")
        tags = []
        p = policy.prefs
        if p:
            if p.target_roles and wanted(j["title"], p.target_roles):
                tags.append("Target role")
            if work_mode(j) in p.modes:
                tags.append("Work mode")
            if contains(j.get("location") or "", p.cities + p.countries):
                tags.append("Location")
            if contains(doc, p.technologies):
                tags.append("Technology")
            if normalized_company(j["company"]) in map(normalized_company, p.preferred_companies):
                tags.append("Preferred company")
        buckets[d.bucket].append(
            dict(
                key=key,
                canonicalId=uid,
                company=j["company"],
                title=j["title"],
                source=source,
                observed=j.get("observed_at"),
                eligibility="ineligible" if legacy_veto else j.get("eligibility") or "unconfirmed",
                technical=fit,
                matched=matched,
                unconfirmed=[s for s in required if s not in matched],
                days=days,
                weights=dict(
                    retrieval=score,
                    urgency=urgency,
                    skills=fit,
                    preferred=len(signals),
                    fresh=0.25 * int(recent),
                ),
                projects=projects,
                experiences=experiences,
                preference=signals,
                priority=priority,
                scoreVersion="v2.1-" + info["method"],
                retrievalMethod=info["method"],
                fallbackReason=info.get("fallback"),
                reasons=d.blocked + d.held,
                readiness="review_required",
                fresh=recent,
                assessment=dict(
                    version=POLICY,
                    eligibility=eligible,
                    technicalFit=fit,
                    preferenceFit=dict(preferredTerms=signals, settings=tags),
                    actionPriority=priority,
                    applicationReadiness="unverified_lead" if lead else "review_required",
                    evidence=d.evidence,
                    sourceLabel=j.get("source_label") or source,
                    upstream=j.get("upstream"),
                    pay=pay_label(j),
                    location=j.get("location"),
                    mode=work_mode(j),
                    projectSignal="inferred_term_overlap",
                    profileSignals=policy.source_facts,
                ),
            )
        )
    if details is not None:
        details.update(
            totals={k: len(v) for k, v in buckets.items()},
            **info,
            offset=offset,
            limit=spec.limit,
            policy=POLICY,
        )
    for name, items in buckets.items():
        items.sort(key=lambda i: (-i["priority"], i["canonicalId"], i["key"]))
        if name == "matches" and spec.rerank_k:
            texts = {key: doc for _, doc, d, key, _ in candidates if d.bucket == "matches"}
            scorer = encoder if encoder is not None else approved()
            report = details if details is not None else {}
            rerank(items, q, texts, spec.rerank_k, scorer, report)
            if report.get("reranked") and getattr(scorer, "revision", None):
                report["rerankRevision"] = scorer.revision
        buckets[name] = items[offset : offset + spec.limit]
    return buckets


class Query(Revision):
    spec: Spec
    save_as: str = Field("", max_length=60)
    profileVersion: int | None = None
    page: int = Field(1, ge=1, le=10000)
    details: bool = False
    saved_name: str = Field("", max_length=60)
    remember: bool = True


class Interpret(Revision):
    text: str = Field(min_length=1, max_length=500)


class Feedback(Revision):
    key: str
    answer: Literal["relevant", "wrong location", "duplicate", "no longer interested", "clear"]


class Forget(Revision):
    name: str = Field("", max_length=60)


@contextmanager
def search_scope(app, body):
    from app.repositories.planning import PlanningState

    if body.remember or body.save_as:
        with edit(app, body.version) as current:
            yield current
        return
    with app.state.sessions.begin() as s:
        s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        row = s.get(PlanningState, "operator")
        if row is None:
            row = PlanningState(id="operator", version=1, data={})
        if row.version != body.version:
            raise HTTPException(409, "stale_workspace")
        yield row.data.get("workbench", {}), s, row


def install(router, app):
    from app.dashboard.aurora_data import catalogue
    from app.workbench.common import history
    from app.workbench.learning import install as install_trial

    install_trial(router, app)

    @router.post("/ranking/interpret")
    def interpret(body: Interpret):
        from app.workbench.planner import interpret as parse

        plan = parse("find " + body.text)
        if plan.tool != "search":
            raise HTTPException(422, "clarify_criteria")
        return plan.spec

    @router.get("/ranking")
    def saved():
        data = history(app).get("workbench", {})
        return dict(
            methods=available(),
            reranker=approved() is not None,
            saved=data.get("queries", {}),
            recent=data.get("recent", []),
            feedback={e["key"]: e["answer"] for e in data.get("feedback", [])},
        )

    @router.put("/ranking/forget")
    def forget(body: Forget):
        with edit(app, body.version) as (local, _, _row):
            if body.name:
                local.get("queries", {}).pop(body.name, None)
            else:
                local.pop("recent", None)
        return {"removed": True}

    @router.post("/ranking")
    def search(body: Query):
        with search_scope(app, body) as (local, s, row):
            source = catalogue(app, row.data, s)
            view = app.state.profiles.read_in(s)
            revision = view.version if view and view.onboarding.origin != "demo" else None
            if "profileVersion" in body.model_fields_set and body.profileVersion != revision:
                raise HTTPException(409, "stale_profile")
            spec = body.spec
            if body.saved_name:
                stored = local.get("queries", {}).get(body.saved_name)
                if not stored:
                    raise HTTPException(409, "missing_search")
                spec = Spec.model_validate(stored)
            from app.repositories.planning import PlanningState

            contact_row = s.get(PlanningState, "automation-history")
            contacts = contact_row.data if contact_row else None
            info = {}
            result = rank(
                source,
                spec,
                confirmed(view),
                clock(),
                contacts,
                track=active_track(view),
                view=view,
                offset=(body.page - 1) * spec.limit,
                details=info,
            )
            params = spec.model_dump(mode="json")
            if body.save_as:
                if (
                    body.save_as not in local.get("queries", {})
                    and len(local.get("queries", {})) >= 40
                ):
                    raise HTTPException(422, "search_limit")
                local.setdefault("queries", {})[body.save_as] = params
            if body.remember and body.page == 1:
                local["recent"] = [params, *[x for x in local.get("recent", []) if x != params]][
                    :10
                ]
            if body.details:
                return dict(groups=result, info=info, profileVersion=revision, spec=params)
            return result

    @router.put("/feedback")
    def feedback(body: Feedback):
        with edit(app, body.version) as (local, s, row):
            if body.answer != "clear" and not any(
                legacy_key(j) == body.key for j in catalogue(app, row.data, s)
            ):
                raise HTTPException(409, "missing_opportunity")
            events = [e for e in local.get("feedback", []) if e["key"] != body.key]
            if body.answer != "clear":
                events.append(dict(key=body.key, answer=body.answer, at=clock().isoformat()))
            local["feedback"] = events[-1000:]
        return {"recorded": body.answer != "clear"}
