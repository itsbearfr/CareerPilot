"""Separate, opt-in, private referral reminders. No communication adapter."""

from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from app.campaigns.prospects import normalized_company
from app.workbench.common import Revision, clock, edit, history
from app.workbench.planner import fingerprint


class Referral(Revision):
    action: Literal["record", "draft", "opt_out"]
    alias: str = Field("", max_length=100)
    company: str = Field("", max_length=150)
    reference: str = Field("", max_length=200)
    source: Literal["voluntarily provided"] = "voluntarily provided"
    consent: bool = False
    key: str = ""
    reminder: str = Field("", max_length=10)
    body: str = Field("", max_length=2000)


def change(local, req, now):
    records = local.setdefault("referrals", {})
    if req.action == "record":
        if (
            not req.consent
            or not req.alias
            or not req.reference
            or not normalized_company(req.company)
        ):
            raise HTTPException(422, "voluntary_contact_only")
        key = fingerprint([req.alias.casefold(), normalized_company(req.company)])
        if key in records or len(records) >= 100:
            raise HTTPException(409, "already_recorded_or_held")
        row = dict(
            key=key,
            alias=req.alias,
            company=req.company,
            consent=True,
            source=req.source,
            reference=req.reference,
            recorded=now.isoformat(),
            reminder="",
            body="",
            permission="draft_only",
        )
        records[key] = row
        return row
    row = records.get(req.key)
    if not row or not row["consent"]:
        raise HTTPException(409, "contact_unavailable")
    if req.action == "opt_out":
        row.update(consent=False, body="", reminder="", reference="", withdrawn=now.isoformat())
    else:
        if req.reminder:
            try:
                date.fromisoformat(req.reminder)
            except ValueError:
                raise HTTPException(422, "reminder_date") from None
        row.update(
            body=req.body
            or f"Hello {row['alias']}, could we discuss a referral at {row['company']}?",
            reminder=req.reminder,
        )
    return row


def install(router, app):
    from app.dashboard.aurora_data import catalogue

    @router.get("/referrals")
    def contacts():
        data = history(app)
        jobs = catalogue(app, data)
        return [
            dict(
                **r,
                roles=[
                    j["title"]
                    for j in jobs
                    if not j.get("closed")
                    and normalized_company(j["company"]) == normalized_company(r["company"])
                ][:10],
            )
            for r in data.get("workbench", {}).get("referrals", {}).values()
        ]

    @router.post("/referrals")
    def update(body: Referral):
        with edit(app, body.version) as (local, s, row):
            return change(local, body, clock())
