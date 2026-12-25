"""Capture reviewed public listing metadata offline. Never dereference pasted URLs."""

import ipaddress
import re
from datetime import timedelta
from typing import Literal
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import Field, field_validator

from app.applications.domain import digest
from app.campaigns.prospects import normalized_company
from app.opportunities.identity import identify
from app.workbench.common import Revision, Strict, clock, edit, history


def public_url(value):
    p = urlsplit(value)
    host = p.hostname or ""
    if (
        p.scheme != "https"
        or p.port not in (None, 443)
        or p.username is not None
        or p.fragment
        or p.query
        or re.search(r"[\s\\\x00-\x1f]", value)
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", host)
        or host.endswith((".local", ".internal", ".localhost"))
    ):
        raise ValueError("public_listing_url_required")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return value
    raise ValueError("domain_required")


class Listing(Strict):
    application_url: str = Field(max_length=2048)
    company: str = Field(min_length=1, max_length=150)
    title: str = Field(min_length=1, max_length=240)
    location: str = Field(default="", max_length=180)
    description: str = Field(default="", max_length=10000)
    external_id: str = Field(default="", max_length=200)
    required_skills: list[str] = Field(default_factory=list, max_length=60)
    work_mode: Literal["unknown", "remote", "onsite", "hybrid"] = "unknown"
    industry: str = Field("", max_length=160)
    company_type: str = Field("", max_length=160)
    closed: bool = False
    route: Literal["manual", "portal_only", "invited_email"] = "manual"
    amount: int | None = Field(None, ge=0, le=10**9)
    currency: str = Field("", pattern="^([A-Z]{3})?$")
    period: Literal["unknown", "month", "year", "once", "hour"] = "unknown"
    countries: list[str] = Field(default_factory=list, max_length=40)
    graduates: list[int] = Field(default_factory=list, max_length=20)
    duration_months: int | None = Field(None, ge=1, le=120)
    posted_at: str | None = Field(None, max_length=35)
    deadline: str | None = Field(None, max_length=35)

    _url = field_validator("application_url")(public_url)


class Batch(Strict):
    source: Literal[
        "manual",
        "github_tracker",
        "greenhouse",
        "lever",
        "ashby",
        "freehire",
        "startup",
        "university",
        "career_page",
        "job_alert",
    ]
    board: str = Field(pattern="^[A-Za-z0-9._-]{1,80}$")
    status: Literal["captured", "partial", "timeout", "throttled", "error"] = "captured"
    jobs: list[Listing] = Field(default_factory=list, max_length=50)


class Review(Revision):
    batch: Batch
    confirm: str | None = None


class Watch(Revision):
    company: str = Field(min_length=1, max_length=150)
    enabled: bool
    evidence: str = Field("", max_length=800)
    field: Literal[
        "products",
        "teams",
        "industry",
        "location",
        "technology",
        "hiring",
        "size",
        "funding",
        "domain",
    ] = "industry"
    source: str = Field("", max_length=2048)


def watch(data, name, enabled):
    key = normalized_company(name)
    if not key:
        raise HTTPException(422, "company_required")
    if key not in data.get("companies", {}) and len(data.get("companies", {})) >= 500:
        raise HTTPException(422, "watch_limit")
    company = data.setdefault("companies", {}).setdefault(key, {"company": name, "evidence": []})
    company["watching"] = enabled
    return company


def monitored(data):
    result = []
    for record in data.get("vacancies", {}).values():
        origins = list(record["sources"].values())
        if not origins:
            continue
        current = max(origins, key=lambda v: (not v["closed"], not v["stale"], v["observed_at"]))
        result.append(
            {
                **current,
                "application_url": record["url"],
                "origins": origins,
                "compensation": {
                    field: current.get(field) for field in ("amount", "currency", "period")
                },
                "stipend": "paid" if current.get("amount") else "unknown",
                "stale": all(o["stale"] or o["closed"] for o in origins),
                "closed": all(o["closed"] for o in origins),
            }
        )
    return result


def ingest(data, batch, now):
    station = batch.source + ":" + batch.board
    registry = data.setdefault("sources", {})
    table = data.setdefault("vacancies", {})
    alerts = data.setdefault("notices", [])
    index = data.setdefault("aliases", {})
    old = registry.get(station, {})
    failure = batch.status not in {"captured", "partial"}
    registry[station] = dict(
        source=station,
        status=batch.status,
        coverage=len(batch.jobs),
        lastSuccess=old.get("lastSuccess") if batch.status != "captured" else now.isoformat(),
        checked=now.isoformat(),
        nextCheck=(now + timedelta(hours=1)).isoformat(),
        cooldown=batch.status == "throttled",
        live=False,
    )
    if failure or batch.status == "partial":
        for entry in table.values():
            for v in entry["sources"].values():
                if v["station"] == station:
                    v["stale"] = True
        if failure:
            return
    for item in batch.jobs:
        j = item.model_dump(exclude_none=True)
        j.update(source=batch.source, board=batch.board, is_fixture=False)
        ident = identify(j)
        canonical = digest(
            [normalized_company(item.company), ident.canonical_url or item.application_url]
        )
        origin = ident.canonical_id
        keys = {index[x] for x in (origin, canonical) if x in index}
        if len(keys) > 1:
            raise HTTPException(409, "ambiguous_source_alias")
        key = next(iter(keys), canonical)
        index[origin] = index[canonical] = key
        if key not in table and len(table) >= 2000:
            raise HTTPException(422, "catalogue_limit")
        entry = table.setdefault(key, {"url": item.application_url, "sources": {}})
        before = entry["sources"]
        if before and any(
            normalized_company(o["company"]) != normalized_company(item.company)
            for o in before.values()
        ):
            raise HTTPException(409, "identity_conflict")
        previous = before.get(origin)
        was_closed = bool(before) and all(o["closed"] for o in before.values())
        fingerprint = digest(j)
        before[origin] = {
            **j,
            "station": station,
            "observed_at": now.isoformat(),
            "fingerprint": fingerprint,
            "stale": False,
            "matching": [],
        }
        kind = None
        if len(before) == 1 and not previous and item.closed:
            continue
        if not was_closed and all(v["closed"] for v in before.values()):
            kind = "closed"
        elif was_closed and not item.closed:
            kind = "reopened"
        elif not previous and len(before) == 1:
            kind = "new"
        elif previous and previous["fingerprint"] != fingerprint:
            kind = "changed"
        if kind:
            alerts.append(
                dict(kind=kind, company=item.company, title=item.title, at=now.isoformat(), id=key)
            )
    data["notices"] = alerts[-200:]
    if len(table) > 5000:
        raise HTTPException(422, "local_catalogue_limit")


def capture_signature(body):
    if body.batch.status != "captured" or not body.batch.jobs:
        raise HTTPException(422, "listing_required")
    return digest([body.version, body.batch.model_dump()])


def confirmed_capture(body):
    signature = capture_signature(body)
    if body.confirm != signature:
        raise HTTPException(409, "preview_changed")
    return signature


def install(router, app):
    from app.workbench.csv_import import Upload, parse

    @router.get("/sources")
    def read_sources():
        data = history(app).get("workbench", {})
        return dict(
            sources=list(data.get("sources", {}).values()),
            companies=list(data.get("companies", {}).values()),
            notices=data.get("notices", [])[-30:][::-1],
        )

    @router.post("/sources")
    def review(body: Review):
        signature = capture_signature(body)
        with edit(app, body.version) as (local, _, _row):
            if not body.confirm:
                titles = {
                    (normalized_company(j["company"]), j["title"].casefold())
                    for j in monitored(local)
                }
                return {
                    "fingerprint": signature,
                    "preview": [
                        dict(
                            company=j.company,
                            title=j.title,
                            possibleDuplicate=(normalized_company(j.company), j.title.casefold())
                            in titles,
                        )
                        for j in body.batch.jobs
                    ],
                }
            confirmed_capture(body)
            ingest(local, body.batch, clock())
        return {"confirmed": True}

    @router.post("/sources/csv")
    def preview_csv(body: Upload):
        batch, errors = parse(body.text, body.source, body.board)
        if errors:
            return {"errors": errors}
        result = review(Review(version=body.version, batch=batch))
        return dict(
            **result, batch=batch.model_dump(exclude_defaults=True, exclude_none=True), errors=[]
        )

    @router.put("/watch")
    def watch_company(body: Watch):
        with edit(app, body.version) as (local, _, _row):
            company = watch(local, body.company, body.enabled)
            if body.evidence:
                try:
                    public_url(body.source)
                except ValueError:
                    raise HTTPException(422, "official_source_required") from None
                if len(company["evidence"]) >= 50:
                    raise HTTPException(422, "evidence_limit")
                company["evidence"].append(
                    dict(
                        field=body.field,
                        value=body.evidence,
                        source=body.source,
                        at=clock().isoformat(),
                    )
                )
        return company
