"""Validated automation proposals. Every occurrence is a private simulation."""

import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from pydantic import Field, model_validator

from app.campaigns.prospects import normalized_company
from app.opportunities.identity import legacy_key
from app.workbench.common import Revision, Strict, clock, confirmed, edit, history
from app.workbench.drafts import Request, job_for, prepare
from app.workbench.planner import fingerprint, interpret
from app.workbench.ranking import Spec, active_track, rank

Step = Literal[
    "find", "digest", "watchlist", "cv", "draft", "replies", "followups", "interview", "analytics"
]
TEMPLATES = {
    "Morning digest": ["find", "digest"],
    "Recently posted": ["find"],
    "Company changes": ["watchlist"],
    "CV preparation": ["find", "cv"],
    "Outreach review": ["find", "draft"],
    "Reply monitoring": ["replies"],
    "Follow-up checks": ["followups"],
    "Interview preparation": ["find", "interview"],
    "Weekly analytics": ["analytics"],
}


class Rule(Strict):
    owner: Literal["operator"] = "operator"
    zone: str = "Asia/Kolkata"
    cadence: Literal["weekday", "daily", "weekly"] = "weekday"
    hour: int = Field(ge=0, le=23)
    minute: int = Field(0, ge=0, le=59)
    spec: Spec
    steps: list[Step] = Field(min_length=1, max_length=5)
    capacity: int = Field(5, ge=1, le=20)
    approval: Literal["review_only"] = "review_only"
    permissions: Literal["local_preview"] = "local_preview"
    expires_days: int = Field(30, ge=1, le=90)

    @model_validator(mode="after")
    def validate_rule(self):
        try:
            ZoneInfo(self.zone)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("timezone") from None
        if self.steps not in TEMPLATES.values():
            raise ValueError("unsupported_order")
        if self.capacity > self.spec.limit:
            raise ValueError("capacity_exceeds_limit")
        return self


def compile_request(prompt):
    q = prompt.lower()
    match = re.search(r"\bat (\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", q)
    plan = interpret(prompt)
    if (
        not match
        or not 0 < int(match[1]) <= 12
        or not re.search(r"\b(weekday|daily)\b", q)
        or "india time" not in q
        or plan.tool != "search"
        or "draft" not in q
        or "review" not in q
        or re.search(
            r"\b(send|submit|apply|post|call|run|execute|delete|publish|upload|email)\b|[{};]|://",
            q,
        )
    ):
        raise ValueError("clarify_schedule_and_filters")
    count = re.search(r"(?:best|top) (five|[0-9]{1,2})\b", q)
    if not count:
        raise ValueError("capacity_required")
    n = 5 if count[1] == "five" else int(count[1])
    return Rule(
        hour=int(match[1]) % 12 + (12 if match[3] == "pm" else 0),
        minute=int(match[2] or 0),
        cadence="weekday" if "weekday" in q else "daily",
        spec=Spec(**{**plan.spec.model_dump(), "limit": n}),
        steps=["find", "draft"],
        capacity=n,
    )


def next_due(rule, now):
    zone = ZoneInfo(rule.zone)
    for offset in range(9):
        local = (now.astimezone(zone) + timedelta(days=offset)).replace(
            hour=rule.hour, minute=rule.minute, second=0, microsecond=0, fold=0
        )
        if rule.cadence == "weekday" and local.weekday() >= 5:
            continue
        if rule.cadence == "weekly" and local.weekday() != 0:
            continue
        instant = local.astimezone(UTC)
        if instant > now and instant.astimezone(zone) == local:
            return instant
    raise ValueError("schedule_unavailable")


def simulate(rule, jobs, view, state, now, contacts=None):
    local = state.get("workbench", {})
    result = rank(
        jobs, rule.spec, confirmed(view), now, contacts, track=active_track(view), view=view
    )
    content = []
    seen = set()
    for item in result["matches"]:
        job = job_for(jobs, item["key"])
        company = normalized_company(job["company"])
        if company in seen or len(content) >= rule.capacity:
            continue
        seen.add(company)
        if "draft" in rule.steps:
            if job.get("route") == "portal_only":
                result["review"].append({**item, "reasons": ["Portal only"]})
                continue
            draft = prepare(Request(version=1, key=legacy_key(job)), job, view, state)
            content.append(draft["subject"] + " · " + draft["body"])
        elif "cv" in rule.steps:
            from app.workbench.studio import build

            content.extend(r["text"] for r in build(job, confirmed(view), "backend")[:2])
        else:
            content.append(job["company"] + " · " + job["title"])
    if rule.steps == ["watchlist"]:
        content = [n["kind"] for n in local.get("notices", [])[-rule.capacity :]]
    if rule.steps == ["replies"] or rule.steps == ["followups"]:
        content = ["Monitoring disconnected. Follow-ups held."]
    if rule.steps == ["analytics"]:
        content = [f"Catalogue size {len(jobs)}. Open Insights for time windows."]
    return dict(
        next=next_due(rule, now).isoformat(),
        content=content[: rule.capacity],
        matches=result["matches"],
        review=result["review"],
        excluded=result["excluded"],
        history_missing=bool(rule.spec.lookback and contacts is None),
        sends=0,
    )


def occurrence(local, uid, revision, instant, now, perform):
    row = local["rules"][uid]
    if row["revision"] != revision or row["status"] != "inactive":
        raise HTTPException(409, "rule_unavailable")
    if instant.tzinfo is None:
        raise HTTPException(422, "timezone_required")
    instant = instant.astimezone(UTC)
    key = fingerprint([uid, revision, instant.isoformat()])
    if key in local.get("runs", {}):
        return local["runs"][key]
    if (
        instant < datetime.fromisoformat(row["created"])
        or instant >= datetime.fromisoformat(row["expires"])
        or not timedelta(0) <= now - instant <= timedelta(minutes=15)
    ):
        raise HTTPException(409, "outside_window")
    if next_due(Rule(**row["rule"]), instant - timedelta(seconds=1)) != instant:
        raise HTTPException(409, "off_schedule")
    output = perform()
    record = dict(
        id=key,
        rule=uid,
        revision=revision,
        at=instant.isoformat(),
        items=len(output["content"]),
        sends=0,
    )
    local.setdefault("runs", {})[key] = record
    return record


class Proposal(Revision):
    profileVersion: int | None = None
    action: Literal["compile", "preview", "save", "pause", "resume", "cancel", "simulate"]
    prompt: str = Field("", max_length=1500)
    rule: Rule | None = None
    uid: str = ""
    stamp: str = ""


def install(router, app):
    from app.dashboard.aurora_data import catalogue
    from app.workbench import automations, recipe

    automations.install(router, app)

    @router.get("/rules")
    def rules():
        local = history(app).get("workbench", {})
        return dict(
            **({"automations": True} if recipe.enabled() else {}),
            templates=TEMPLATES,
            rules=local.get("rules", {}),
            runs=list(local.get("runs", {}).values())[-20:],
        )

    @router.post("/rules")
    def update(body: Proposal):
        if body.action == "compile":
            try:
                return compile_request(body.prompt)
            except ValueError:
                raise HTTPException(422, "clarify_request") from None
        with edit(app, body.version) as (local, s, row):
            saved = local.get("rules", {}).get(body.uid)
            if body.uid and not saved:
                raise HTTPException(409, "unknown_rule")
            now = clock()
            if saved and saved["status"] == "cancelled":
                raise HTTPException(409, "cancelled")
            if body.action in {"pause", "resume", "cancel"}:
                if not saved:
                    raise HTTPException(409, "missing_rule")
                saved["status"] = {"pause": "paused", "resume": "inactive", "cancel": "cancelled"}[
                    body.action
                ]
                saved["audit"].append([now.isoformat(), body.action])
                return saved
            rule = Rule(**saved["rule"]) if saved and body.action == "simulate" else body.rule
            if not rule:
                raise HTTPException(422, "missing_rule")
            jobs = catalogue(app, row.data, s)
            view = app.state.profiles.read_in(s)
            if "profileVersion" in body.model_fields_set and body.profileVersion != (
                view.version if view and view.onboarding.origin != "demo" else None
            ):
                raise HTTPException(409, "stale_profile")
            spec = rule.model_dump()
            response = simulate(rule, jobs, view, row.data, now)
            stamp = fingerprint(
                [body.uid, body.version, spec, response, view.revision if view else None]
            )
            if body.action == "preview":
                return dict(stamp=stamp, **response)
            if body.action == "simulate" and saved:
                due = next_due(rule, now)
                return occurrence(
                    local,
                    body.uid,
                    saved["revision"],
                    due,
                    due,
                    lambda: simulate(rule, jobs, view, row.data, due),
                )
            if body.action != "save" or body.stamp != stamp:
                raise HTTPException(409, "preview_required")
            uid = body.uid or fingerprint([spec, now.isoformat()])
            if not saved and len(local.get("rules", {})) >= 50:
                raise HTTPException(422, "limit")
            record = dict(
                rule=spec,
                revision=saved["revision"] + 1 if saved else 1,
                status="inactive",
                created=now.isoformat(),
                expires=(now + timedelta(days=rule.expires_days)).isoformat(),
                audit=(saved["audit"] if saved else []) + [[now.isoformat(), "save", spec]],
            )
            local.setdefault("rules", {})[uid] = record
            return record
