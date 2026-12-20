"""Opt-in advisory filters ahead of shared ranking and pagination."""

import re
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.campaigns.prospects import normalized_company
from app.opportunities.schemas import BrowserQuery, OpportunityQuery, SavedState
from app.opportunities.search import recommendation_conflicts
from app.opportunities.service import OpportunityService
from app.profiles.schemas import Model
from app.profiles.store import active, normalized
from app.repositories.planning import PlanningState

ROLE_TERMS = {
    "ai engineering": ["ai", "artificial intelligence", "genai"],
    "machine learning": ["machine learning", "ml"],
    "backend development": ["backend", "back-end"],
    "software engineering": ["software", "sde"],
    "data science": ["data science", "data scientist"],
    "full stack": ["full stack", "full-stack"],
    "data engineering": ["data engineering", "data engineer"],
    "research": ["research"],
}


class Search(BrowserQuery):
    view: Literal["workspace", "product"] = "workspace"
    bucket: Literal["matches", "review"] = "matches"


class Result(Model):
    key: str
    title: str
    company: str
    location: str | None
    application_url: str
    pay: str
    signals: list[str]
    considerations: list[str]
    skills: list[str]
    eligibility: str
    company_observed: bool


class Page(Model):
    items: list[Result]
    total: int
    page: int
    pages: int
    version: int
    preference_version: int


def contains(haystack, options):
    value = normalized(haystack or "")
    return any(re.search(r"(?<!\w)" + re.escape(normalized(x)) + r"(?!\w)", value) for x in options)


def role(title, roles):
    return any(contains(title, ROLE_TERMS.get(normalized(v), [v])) for v in roles)


def compensation(job, p):
    known = normalized(str(job.get("stipend") or ""))
    if known == "unpaid":
        return ("exclude" if p.paid_only or (p.amount or 0) > 0 else p.unpaid), "unpaid"
    data = job.get("compensation")
    if isinstance(data, dict) and data.get("amount") is not None:
        try:
            value = Decimal(str(data["amount"]))
        except InvalidOperation:
            value = None
        if value is not None and value.is_finite() and value >= 0:
            if value == 0:
                return ("exclude" if p.paid_only or (p.amount or 0) > 0 else p.unpaid), "unpaid"
            if p.amount is not None:
                if data.get("currency") != p.currency or data.get("period") != p.period:
                    return p.unknown_pay, "incomparable"
                if value < p.amount:
                    return "exclude", "below_minimum"
            return "include", "paid"
    if known == "paid" and p.amount is None:
        return "include", "paid"
    return p.unknown_pay, "unknown" if known != "paid" else "amount_unknown"


def evaluate(job, p, company=None):
    title, location = job["title"], job.get("location") or ""
    name = normalized_company(job["company"])
    pay_rule, pay = compensation(job, p)
    if (
        pay_rule == "exclude"
        or role(title, p.excluded_roles)
        or name in map(normalized_company, p.excluded_companies)
        or contains(location, p.excluded_locations)
    ):
        return None
    mode = {"on-site": "onsite"}.get(job.get("work_mode"), job.get("work_mode"))
    text = title + " " + (job.get("description") or "")
    signals = []
    checks = {
        "roles": role(title, p.target_roles),
        "locations": contains(location, p.cities + p.countries),
        "modes": mode in p.modes,
        "companies": name in map(normalized_company, p.preferred_companies),
        "duration": p.duration_months is not None
        and p.duration_months == job.get("duration_months"),
        "technologies": contains(text, p.technologies),
    }
    if not all(checks[field] for field in p.required):
        return None
    signals.extend(k for k, v in checks.items() if v)
    if company:
        for key, choices in [
            ("industry", p.industries),
            ("funding_stage", p.funding_stages),
            ("size", p.company_sizes),
            ("company_type", p.company_types),
        ]:
            if contains(str(company.get(key) or ""), choices):
                signals.append(key)
        if company.get("startup") is True and contains("startups", p.company_types):
            signals.append("startup")
    notes = []
    bucket = "review" if pay_rule == "review" else "matches"
    if mode == "remote":
        notes.append("Confirm remote work eligibility with the employer.")
    if p.geographic_restrictions:
        region = job.get("remote_countries") if mode == "remote" else [job.get("work_country")]
        if not isinstance(region, list) or not any(region):
            bucket = "review"
            notes.append("Geographic eligibility is unknown.")
        elif not any(
            normalized(x) in map(normalized, p.geographic_restrictions)
            for x in region
            if isinstance(x, str)
        ):
            return None
    if pay in {"unknown", "amount_unknown", "incomparable"}:
        notes.append("Check pay, currency and period.")
    return bucket, pay, signals, notes


def for_chat(store, catalog):
    view = store.read()
    if not view:
        return catalog
    return [
        j for j in catalog if (result := evaluate(j, view.preferences)) and result[0] == "matches"
    ]


def search(store, catalog, body):
    from app.profiles.store import Conflict

    view = store.read()
    if not view or body.expected_version is not None and view.version != body.expected_version:
        raise Conflict("stale_profile_reload")
    with store.sessions() as s:
        row = s.get(PlanningState, "operator")
        data = row.data if row else {}
    registry = {
        normalized_company(c["name"]): c
        for c in data.get("company_prospects", [])
        if isinstance(c, dict) and c.get("name")
    }

    query = OpportunityQuery.model_validate(body.model_dump(exclude={"expected_version", "bucket"}))
    if view.preferences.track and "track" not in body.model_fields_set:
        query = query.model_copy(update={"track": view.preferences.track})

    def selected():
        rows = []
        for j in catalog:
            if (
                query.scope == "active"
                and query.eligibility != "ineligible"
                and recommendation_conflicts(j, query.track)
            ):
                continue
            company = registry.get(normalized_company(j["company"]))
            outcome = evaluate(j, view.preferences, company)
            if outcome and outcome[0] == body.bucket:
                rows.append(j)
        return rows

    result = OpportunityService(selected).query(query, SavedState.from_data(data))
    items = []
    for j in result.items:
        company = registry.get(normalized_company(j["company"]))
        _, pay, signals, notes = evaluate(j, view.preferences, company)
        description = j["title"] + " " + (j.get("description") or "")
        skills = [
            f.value
            for f in view.facts
            if active(f) and f.kind == "skill" and contains(description, [f.value])
        ]
        pref = view.preferences
        windows = [
            w for w in view.windows if w.confirmed and (not pref.track or w.track == pref.track)
        ]
        if (
            windows
            and j.get("duration_months")
            and any(w.duration_months == j["duration_months"] for w in windows)
        ):
            signals.append("availability_duration")
        if (
            pref.weekly_hours
            and j.get("hours_per_week") is not None
            and (j["hours_per_week"] > pref.weekly_hours)
        ):
            notes.append("Hours exceed your preferred week.")
        if (
            pref.graduation_year
            and j.get("graduation_years")
            and (pref.graduation_year not in j["graduation_years"])
        ):
            notes.append("Check graduation-year restrictions.")
        items.append(
            Result(
                key=j["key"],
                title=j["title"],
                company=j["company"],
                location=j.get("location"),
                application_url=j["application_url"],
                pay=pay,
                signals=signals,
                considerations=notes,
                skills=skills,
                company_observed=bool(company),
                eligibility=j.get("eligibility") or "unconfirmed",
            )
        )
    return Page(
        items=items,
        total=result.total,
        page=result.page,
        pages=result.pages,
        version=view.version,
        preference_version=view.preference_version,
    )
