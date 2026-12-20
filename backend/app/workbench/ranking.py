"""Evidence-based search, separate from the legacy action and matching policies."""

import math
import os
import re
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, field_validator

from app.campaigns.prospects import normalized_company
from app.opportunities.identity import legacy_key
from app.opportunities.search import (
    fresh,
    listing_contains,
    listing_text,
    recommendation_conflicts,
    work_mode,
)
from app.profiles.search import compensation, contains, role
from app.workbench.common import Revision, Strict, clock, confirmed, edit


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

    @field_validator("roles", "preferred", "required", "exclude", "locations")
    @classmethod
    def bounded_terms(cls, v):
        if len(v) > 50 or any(not s or len(s) > 150 for s in v):
            raise ValueError("search_terms")
        return v

    @field_validator("after")
    @classmethod
    def valid_date(cls, v):
        return date.fromisoformat(v).isoformat() if v else None

    lookback: int = Field(0, ge=0, le=3650)
    limit: int = Field(10, ge=1, le=50)
    retrieval: Literal["keyword", "bm25", "minilm", "hybrid"] = "keyword"


def tokens(value):
    return re.findall(r"[\w+#]+", value.casefold())


def bm25(documents, query):
    docs = [Counter(tokens(v)) for v in documents]
    avg = sum(c.total() for c in docs) / max(len(docs), 1) or 1
    weights = {
        t: math.log((len(docs) + 1) / (sum(t in c for c in docs) + 0.5)) for t in set(tokens(query))
    }
    return [
        sum(
            w * (2.2 * c[t]) / (c[t] + 1.2 * (0.25 + 0.75 * c.total() / avg))
            for t, w in weights.items()
        )
        for c in docs
    ]


def location(name):
    return re.sub(r"\bbangalore\b", "bengaluru", name.casefold())


@lru_cache(maxsize=1)
def model():
    from app.intelligence.semantic import LocalEmbeddings

    return LocalEmbeddings()


def available():
    assets = Path(__file__).resolve().parents[3] / "private/models/minilm/manifest.json"
    if os.getenv("CAREERPILOT_LOCAL_MINILM") == "1" and assets.is_file():
        return ["keyword", "bm25", "minilm", "hybrid"]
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


def rank(jobs, spec, facts, now, contacts=None, *, track="summer_2027"):
    jobs = list({legacy_key(j): j for j in jobs}.values())
    candidates = []
    buckets = {"matches": [], "review": [], "excluded": []}
    skills = [f.value for f in facts if f.kind == "skill"]
    for j in jobs:
        doc = listing_text(j)
        veto, unknown = [], []

        def check(known, ok, label, unknown=unknown, veto=veto):
            if not known:
                unknown.append(label + " unknown")
            elif not ok:
                veto.append(label + " conflict")

        employer = normalized_company(j["company"])
        if j.get("closed") or j.get("link_status") in {"closed", "removed"}:
            veto.append("Closed")
        if j.get("stale"):
            unknown.append("Stale capture")
        if any(e and normalized_company(e) == employer for e in spec.exclude):
            veto.append("Excluded company")
        conflicts = recommendation_conflicts(j, track)
        veto.extend(conflicts)
        if spec.roles and not role(j["title"], spec.roles):
            veto.append("Role")
        for term in spec.required:
            if not listing_contains(doc, term):
                veto.append("Missing listing term " + term)
        for field, wanted in (
            ("work_mode", spec.mode),
            ("industry", spec.industry),
            ("company_type", spec.employer_type),
        ):
            if wanted:
                v = work_mode(j) if field == "work_mode" else j.get(field)
                check(v and v != "unknown", str(v).lower() == wanted.lower(), field)
        place = j.get("location") or ""
        if spec.locations:
            check(
                place, contains(location(place), [location(v) for v in spec.locations]), "Location"
            )
        if spec.country:
            allowed = j.get("countries") or j.get("eligible_countries") or []
            check(
                allowed,
                any(str(v).casefold() in {spec.country.casefold(), "worldwide"} for v in allowed),
                "Country permission",
            )
        if spec.graduate:
            yrs = j.get("graduates") or j.get("graduation_years") or []
            check(yrs, spec.graduate in yrs, "Graduation year")
        if spec.amount is not None or spec.paid_only or spec.unpaid == "exclude":
            rule, why = compensation(j, spec)
            if rule != "include":
                (veto if rule == "exclude" else unknown).append("Pay " + why)
        if spec.minimum_months:
            months = j.get("duration_months")
            check(
                months,
                isinstance(months, (int, float)) and months >= spec.minimum_months,
                "Duration",
            )
        for key, cutoff in (
            ("posted_at", date.fromisoformat(spec.after) if spec.after else None),
            ("deadline", now.date()),
        ):
            if not cutoff or (key == "deadline" and not j.get(key)):
                continue
            try:
                if date.fromisoformat(str(j.get(key))[:10]) < cutoff:
                    veto.append(key)
            except ValueError:
                unknown.append(key + " unknown")
        if spec.lookback:
            if contacts is None:
                unknown.append("Contact history unavailable")
            elif employer in contacts and contacts[employer] >= now - timedelta(days=spec.lookback):
                veto.append("Recently contacted")
        candidates.append((j, doc, conflicts, veto, unknown))

    # Hard exclusions must not affect BM25 document frequencies or consume a result slot.
    q = " ".join(spec.roles + spec.preferred + spec.required)
    documents = [doc for _, doc, _, veto, _ in candidates if not veto]
    scores = iter(retrieval(documents, q, spec.retrieval))
    for j, doc, conflicts, veto, unknown in candidates:
        score = 0 if veto else next(scores)
        required = j.get("required_skills") or []
        matched = [s for s in required if contains(" ".join(skills), [s])]
        projects = [
            f.id for f in facts if f.kind == "project" and set(tokens(f.value)) & set(tokens(doc))
        ]
        signals = [x for x in spec.preferred if contains(doc, [x])]
        fit = round(len(matched) / len(required), 3) if required else None
        try:
            days = (date.fromisoformat(str(j.get("deadline"))[:10]) - now.date()).days
        except ValueError:
            days = None
        urgency = 0.25 if days is not None and 0 <= days <= 7 else 0
        priority = round(score + urgency + (fit or 0) + len(signals) + 0.25 * int(fresh(j, now)), 4)
        bucket = "excluded" if veto else "review" if unknown else "matches"
        buckets[bucket].append(
            dict(
                key=legacy_key(j),
                company=j["company"],
                title=j["title"],
                source=j.get("source"),
                observed=j.get("observed_at"),
                eligibility="ineligible" if conflicts else j.get("eligibility") or "unconfirmed",
                technical=fit,
                matched=matched,
                unconfirmed=[s for s in required if s not in matched],
                days=days,
                weights=dict(
                    retrieval=score,
                    urgency=urgency,
                    skills=fit,
                    preferred=len(signals),
                    fresh=0.25 * int(fresh(j, now)),
                ),
                projects=projects,
                preference=signals,
                priority=priority,
                scoreVersion="v2.1-" + spec.retrieval,
                reasons=veto + unknown,
                readiness="review_required",
                fresh=fresh(j, now),
            )
        )
    for name, items in buckets.items():
        buckets[name] = sorted(items, key=lambda i: (-i["priority"], i["key"]))[: spec.limit]
    return buckets


class Query(Revision):
    spec: Spec
    save_as: str = Field("", max_length=60)


class Feedback(Revision):
    key: str
    answer: Literal["relevant", "wrong location", "duplicate", "no longer interested"]


def install(router, app):
    from app.dashboard.aurora_data import catalogue
    from app.workbench.common import history

    @router.get("/ranking")
    def saved():
        data = history(app).get("workbench", {})
        return dict(
            methods=available(), saved=data.get("queries", {}), recent=data.get("recent", [])
        )

    @router.post("/ranking")
    def search(body: Query):
        with edit(app, body.version) as (local, s, row):
            source = catalogue(app, row.data)
            view = app.state.profiles.read_in(s)
            result = rank(source, body.spec, confirmed(view), clock(), track=active_track(view))
            params = body.spec.model_dump(mode="json")
            if body.save_as:
                if (
                    body.save_as not in local.get("queries", {})
                    and len(local.get("queries", {})) >= 40
                ):
                    raise HTTPException(422, "search_limit")
                local.setdefault("queries", {})[body.save_as] = params
            local["recent"] = [params, *[x for x in local.get("recent", []) if x != params]][:10]
            return result

    @router.put("/feedback")
    def feedback(body: Feedback):
        with edit(app, body.version) as (local, s, row):
            if not any(legacy_key(j) == body.key for j in catalogue(app, row.data)):
                raise HTTPException(409, "missing_opportunity")
            local["feedback"] = [
                *local.get("feedback", []),
                dict(key=body.key, answer=body.answer, at=clock().isoformat()),
            ][-1000:]
        return {"recorded": True}
