"""Filter the current catalogue without changing its evidence or scoring."""

from datetime import date
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.dashboard.aurora_home import instant, strings
from app.opportunities.search import fresh, matching_for
from app.repositories.planning import state

Term = Annotated[str, Field(max_length=100)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Filters(Strict):
    role: Term = ""
    employer: Annotated[str, Field(max_length=500)] = ""
    company: Term = ""
    location: Term = ""
    skill: Term = ""
    category: Term = ""
    source: Term = ""
    track: Term = ""
    duration: Term = ""
    stipend: Term = ""
    eligibility: Term = ""
    status: Term = ""
    saved: Literal["", "yes", "no"] = ""
    freshness: Literal["", "recent", "older", "unknown"] = ""
    minimum: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    sort: Literal["rank", "company", "recent", "deadline"] = "rank"
    posted: Term = ""
    due: Term = ""


class Criteria(Strict):
    text: Term = ""
    mode: Literal["", "remote", "hybrid", "onsite"] = ""
    filters: Filters = Field(default_factory=Filters)


class SearchChange(Strict):
    version: int = Field(ge=1)
    profileVersion: int | None = Field(ge=1)
    id: Term = ""
    name: Term = ""
    criteria: Criteria | None = None
    delete: bool = False


def change_search(s, body):
    row = state(s)
    saved = list(row.data.get("aurora_searches", []))
    existing = next((i for i, v in enumerate(saved) if v["id"] == body.id), None)
    if row.version != body.version or (body.id and existing is None):
        raise HTTPException(409, "stale_workspace")
    if body.delete:
        if existing is None:
            raise HTTPException(422, "search_required")
        saved.pop(existing)
    else:
        if not body.name.strip() or body.criteria is None:
            raise HTTPException(422, "criteria_required")
        item = dict(
            id=body.id or str(uuid4()), name=body.name.strip(), criteria=body.criteria.model_dump()
        )
        if existing is not None:
            saved[existing] = item
        elif len(saved) < 40:
            saved.append(item)
        else:
            raise HTTPException(422, "search_limit")
    row.data = {**row.data, "aurora_searches": saved}
    row.version += 1
    return {"version": row.version}


def day(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def deadline(job):
    return day(job.get("deadline") or job.get("application_deadline"))


def filter_rows(rows, f, track, saved, now, statuses):
    from app.campaigns.prospects import normalized_company

    def accepts(j):
        if f.employer and normalized_company(f.employer) != normalized_company(j["company"]):
            return False
        if f.saved and (j["key"] in saved) != (f.saved == "yes"):
            return False
        if f.status and statuses.get(j["key"], "none") != f.status:
            return False
        if f.freshness:
            observed = instant(j.get("observed_at"))
            age = (
                "unknown"
                if not observed or observed > now
                else ("recent" if fresh(j, now) else "older")
            )
            if age != f.freshness:
                return False
        if f.due and (not deadline(j) or deadline(j) > (day(f.due) or date.min)):
            return False
        if f.posted and (
            not day(j.get("posted_at")) or day(j.get("posted_at")) < (day(f.posted) or date.max)
        ):
            return False
        if f.source and f.source.casefold() not in str(j.get("source") or "").casefold():
            return False
        if f.category and f.category.casefold() not in str(j.get("category") or "").casefold():
            return False
        if (
            f.skill
            and f.skill.casefold()
            not in " ".join(strings(j.get("required_skills") or j.get("skills"))).casefold()
        ):
            return False
        m = matching_for(j, track)
        if f.track and not m:
            return False
        if f.minimum is not None and (
            not m or m.get("alignment_score") is None or m["alignment_score"] < f.minimum
        ):
            return False
        return (
            not f.eligibility
            or (
                (m or {}).get("application_policy", {}).get("eligibility")
                or j.get("eligibility")
                or "unknown"
            )
            == f.eligibility
        )

    return [j for j in rows if accepts(j)]


def sort_key(name):
    if name == "company":
        return lambda j: j["company"].casefold()
    if name == "deadline":
        return lambda j: deadline(j) or date.max
    if name == "recent":
        return lambda j: -(day(j.get("observed_at")) or date.min).toordinal()
    return None


def directory(s, jobs, applications, query, page, watched=None):
    from sqlalchemy import select

    from app.applications.domain import digest
    from app.campaigns.prospects import normalized_company
    from app.models import Outreach, RecruiterContact
    from app.opportunities.projections import relevant

    groups = {}
    for job in jobs:
        name = normalized_company(job["company"])
        if normalized_company(query) not in name or not relevant(job):
            continue
        item = groups.setdefault(name, dict(company=job["company"], sources=set(), roles=set()))
        item["roles"].add(job["application_url"])
        if job.get("source"):
            item["sources"].add(job["source"])
    for name, record in (watched or {}).items():
        if record.get("watching") and normalized_company(query) in name:
            groups.setdefault(name, dict(company=record["company"], roles=set(), sources=set()))
    names = sorted(groups)[(page - 1) * 12 : page * 12]
    keys = [digest(n) for n in names]
    contacts = s.execute(
        select(
            RecruiterContact.company_key, RecruiterContact.verified, RecruiterContact.opted_out
        ).where(RecruiterContact.company_key.in_(keys))
    ).all()
    outreach = s.execute(
        select(Outreach.company_key, Outreach.status).where(Outreach.company_key.in_(keys))
    ).all()
    items = []
    for n, key in zip(names, keys, strict=True):
        g = groups[n]
        items.append(
            dict(
                company=g["company"],
                sources=sorted(g["sources"]),
                count=len(g["roles"]),
                applications=[
                    a.title + " · " + a.status
                    for a in applications
                    if normalized_company(a.company) == n
                ],
                contacts=[
                    "Opted out"
                    if c.opted_out
                    else "Verified record"
                    if c.verified
                    else "Unverified"
                    for c in contacts
                    if c.company_key == key
                ],
                outreach=[o.status for o in outreach if o.company_key == key],
            )
        )
    return dict(items=items, total=len(groups))
