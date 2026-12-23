"""Version two local recipes. The only compiler used by chat and the editor."""

import os
import re
from datetime import UTC, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator

from app.workbench.common import Strict
from app.workbench.planner import interpret
from app.workbench.ranking import Spec
from app.workbench.rules import TEMPLATES, Rule, Step

DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
ROLES = "ai backend frontend ml data design software nlp devops marketing".split()
OUTPUT = dict(
    find="catalogue shortlist", draft="unsent enquiries", cv="CV drafts", digest="private digest"
)
UNAVAILABLE = dict(
    watchlist="Use the manual watchlist. Automatic change capture is disconnected.",
    replies="Mailbox monitoring is disconnected.",
    followups="Mailbox and prior-outcome checks required.",
    interview="Choose one vacancy manually in the Review desk.",
    analytics="Use Insights for manual analysis.",
)
CHOICE = (
    "Which drafts should I prepare for review? Choose unsent enquiry drafts or separate CV drafts."
)
ZONE = "Which timezone should I use? Try India time or UTC."


def enabled():
    return os.getenv("CAREERPILOT_AUTOMATIONS") == "1"


class Schedule(Strict):
    schemaVersion: Literal[2] = 2
    days: list[int] = Field(min_length=1, max_length=7)
    zone: str = Field(max_length=60, pattern="^[a-zA-Z]+(/[A-Za-z_+-]+)*$")
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)
    expires_days: int = Field(30, ge=1, le=90)
    source: Literal["stored"] = "stored"
    steps: list[Step] = Field(min_length=1, max_length=2)
    capacity: int = Field(ge=1, le=20)
    review: Literal["required"] = "required"
    distinct: Literal["opportunity_then_company"] = "opportunity_then_company"
    spec: Spec
    recent: bool = False
    pending: list[Literal["draft", "zone"]] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def check(self):
        if sorted(set(self.days)) != self.days or min(self.days) < 0 or max(self.days) > 6:
            raise ValueError("weekdays")
        spec = self.spec
        allowed = Spec(
            roles=spec.roles,
            mode=spec.mode,
            country=spec.country,
            graduate=spec.graduate,
            amount=spec.amount,
            lookback=spec.lookback,
            limit=self.capacity,
            unpaid="exclude" if spec.amount else "include",
        )
        if (
            spec != allowed
            or not set(spec.roles) <= set(ROLES)
            or len(set(spec.roles)) != len(spec.roles)
            or spec.country not in {"", "India"}
            or (spec.amount is not None and not 0 < spec.amount <= 10000000)
            or spec.lookback > 365
            or ("draft" in self.steps and not spec.lookback)
            or ("draft" in self.pending and self.steps != ["find"])
        ):
            raise ValueError("unsupported_filters")
        # Reuse the original typed order, timezone, capacity and permission checks.
        Rule(
            zone=self.zone,
            hour=self.hour,
            minute=self.minute,
            expires_days=self.expires_days,
            spec=spec,
            steps=self.steps,
            capacity=self.capacity,
        )
        return self

    def schedule(self):
        return (
            f"{', '.join(DAYS[d][:3] for d in self.days)} at {self.hour:02}:{self.minute:02} "
            + ("timezone needed" if "zone" in self.pending else self.zone)
        )

    def summary(self):
        s = self.spec
        target = (
            "draft type needed"
            if "draft" in self.pending
            else OUTPUT.get(self.steps[-1], self.steps[-1])
        )
        labels = [
            self.schedule(),
            s.mode,
            " or ".join(s.roles),
            s.country,
            f"class of {s.graduate}" if s.graduate else "",
            f"at least ₹{s.amount:,}/month" if s.amount else "",
            f"exclude last {s.lookback} days of company contact" if s.lookback else "",
            "last 7 days" if self.recent else "",
            f"up to {self.capacity} {target}",
            f"{self.expires_days} days",
            "review only",
        ]
        return " · ".join(filter(None, labels))


def upcoming(plan, now, end=None):
    zone = ZoneInfo(plan.zone)
    out = []
    for d in range(23):
        local = (now.astimezone(zone) + timedelta(days=d)).replace(
            hour=plan.hour, minute=plan.minute, second=0, microsecond=0, fold=0
        )
        utc = local.astimezone(UTC)
        if (
            local.weekday() in plan.days
            and utc > now
            and (not end or utc < end)
            and utc.astimezone(zone) == local
        ):
            out.append(local.isoformat())
            if len(out) == 3:
                break
    return out


def templates():
    return {
        label: describe(
            Schedule(
                days=[0] if label.startswith("Weekly") else list(range(5)),
                zone="Asia/Kolkata",
                hour=8,
                minute=0,
                steps=steps,
                capacity=5,
                recent=label == "Recently posted",
                spec=Spec(lookback=30 if "draft" in steps else 0, limit=5),
            )
        )
        for label, steps in TEMPLATES.items()
    }


def blocked(step):
    if step == "analytics":
        from app.workbench.reporting import enabled

        if enabled():
            return ""
    if step == "interview":
        from app.workbench.preparation import enabled

        if enabled():
            return ""
    return UNAVAILABLE.get(step, "")


def describe(plan):
    question = ZONE if "zone" in plan.pending else CHOICE if "draft" in plan.pending else ""
    return dict(
        rule=plan.model_dump(),
        question=question,
        summary=plan.summary(),
        blocked=blocked(plan.steps[-1]),
        dependencies=[dict(step=s, after=plan.steps[:i]) for i, s in enumerate(plan.steps)],
    )


def recognize(q, prior):
    return bool(
        re.search(r"\b(?:every|weekdays?|daily|automations?|each weekday)\b", q, re.I)
        or (
            prior
            and re.match(
                r"(make|change|only|at |use |move |unsent |enquir|cv\b|india "
                r"time|utc|ist\b|prepare |send |submit )",
                q,
                re.I,
            )
        )
    )


WORDS = set(
    (
        "every each weekday weekdays daily day monday through to friday from and at "
        "am pm india time indian standard ist utc find search for show list recommend "
        "remote "
        "ai backend internships internship roles or open students student in "
        "graduating graduates class of eligible based require requires with minimum "
        "stipend paying pay paid least monthly per month inr k "
        "exclude excluding skip ignore companies company employers i have already "
        "contacted within the last past days prepare create generate write drafts "
        "draft my best top matches match let me review them "
        "please only make that change move it instead use unsent enquiry enquiries "
        "inquiry inquiries outreach email cv resume résumés résumé separate one two "
        "three four five six seven eight nine ten"
    ).split()
    + ROLES
    + [d.lower() for d in DAYS]
)
NUM = "zero one two three four five six seven eight nine ten".split()


def parse(text, previous=None):
    q = (
        " ".join(text.casefold().split())
        .replace("back-end", "backend")
        .replace("artificial intelligence", "ai")
    )
    if re.search(r"[^a-zé0-9₹ ,.:?!/-]|://|\b\w+\.\w|--|[/](?!mo(?:nth)?\b)", q):
        raise ValueError("Unsupported syntax. Use plain schedule and filter words only.")
    q = q.replace("/month", " per month").replace("/mo", " per month").replace("mon-fri", "weekday")
    if re.search(r"\bemail (?!drafts?\b)|\bonly (?:ai|backend|remote|india)\b", q):
        raise ValueError("Only unsent review drafts with explicit search criteria are supported.")
    if re.search(r"\b(?:exclude|excluding|skip|ignore) (?!companies|employers)", q):
        raise ValueError("Only a company contact lookback is supported for exclusions.")
    extra = set(re.findall(r"[a-zé]+", q)) - WORDS
    if extra:
        raise ValueError(
            "Unsupported clause. Only stored search and review drafts are available. "
            "Remove unsupported terms such as " + ", ".join(sorted(extra)[:3])[:65] + "."
        )
    full = bool(re.search(r"\b(find|search|list|show|recommend)\b", q))
    base = Schedule.model_validate(previous).model_dump() if previous and not full else {}
    if not base and not full:
        raise ValueError("Which internships should I find? Include the filters and a review limit.")
    if base:
        q_allowed = (
            (
                "make that change move it to at and only instead use prepare review for me my "
                "please the time india indian standard ist utc unsent enquiry enquiries "
                "inquiry inquiries outreach email cv resume résumé separate drafts draft top "
                "best matches weekday weekdays daily every day am pm"
            ).split()
            + NUM
            + [d.lower() for d in DAYS]
        )
        if set(re.findall("[a-zé]+", q)) - set(q_allowed):
            raise ValueError(
                "Please edit these filters in Automations or restate the complete search."
            )
    pending = base.get("pending", [])
    days = [i for i, d in enumerate(DAYS) if re.search(rf"\b{d.lower()}\b", q)]
    weekday = bool(re.search(r"weekdays?|monday (?:through|to) friday", q))
    daily = "daily" in q or "every day" in q
    if (weekday and daily) or (
        days and (weekday or daily) and not re.search("monday (through|to) friday", q)
    ):
        raise ValueError("Choose one recurrence.")
    if weekday or daily or days:
        base["days"] = list(range(5 if weekday else 7)) if weekday or daily else days
    if not base.get("days"):
        raise ValueError("Which weekdays should I use?")
    times = re.findall(r"\b(?:at |to )?(\d{1,2})(?::(\d{2})\s*(am|pm)?|\s*(am|pm))\b", q)
    if len(times) > 1:
        raise ValueError("Choose one time.")
    if times:
        h, m, a, b = times[0]
        if (a or b) and not 1 <= int(h) <= 12:
            raise ValueError("Choose a valid hour.")
        base.update(
            hour=int(h) % 12 + (12 if (a or b) == "pm" else 0) if a or b else int(h),
            minute=int(m or 0),
        )
    if "hour" not in base:
        raise ValueError("What time? Include AM or PM or use HH:MM.")
    zones = set(
        "UTC" if s == "utc" else "Asia/Kolkata"
        for s in re.findall(r"\b(?:ist|india time|indian standard time|utc)\b", q)
    )
    if len(zones) > 1:
        raise ValueError("Choose one timezone.")
    if zones:
        base.update(zone=next(iter(zones)))
        pending = [p for p in pending if p != "zone"]
    if "zone" not in base:
        base.update(zone="UTC")
        pending.append("zone")
    counts = re.findall(r"\b(?:best|top|only)\s+(\d+|" + "|".join(NUM) + r")\b", q)
    if len(counts) > 1:
        raise ValueError("Choose one draft limit.")
    if counts:
        base["capacity"] = NUM.index(counts[0]) if counts[0] in NUM else int(counts[0])
    if "capacity" not in base:
        raise ValueError("How many results should I prepare? Use top 1 to 20.")
    if full:
        search = re.sub(r"india time|indian standard time|\b(?:cv|résumé|resume)\b", "", q)
        parsed = interpret(search)
        if parsed.tool != "search" or not parsed.spec.roles:
            raise ValueError("Specify role families and one minimum monthly stipend in INR.")
        s = parsed.spec
        if ("contacted" in q or re.search("exclude|excluding|skip|ignore", q)) and not s.lookback:
            raise ValueError("How many days of contacted companies should I exclude?")
        if s.amount is not None and s.period != "month":
            raise ValueError("Only monthly INR is supported.")
        base.update(spec=s.model_dump(), steps=["find"])
        if s.amount:
            base["spec"]["unpaid"] = "exclude"
        if "draft" in q:
            pending.append("draft")
    # Account for all quantities, including unsupported bounds.
    tail = re.sub(r"\b\d{1,2}(?::\d{2}\s*(?:am|pm)?|\s*(?:am|pm))\b|(?:only|best|top) \d+\b", "", q)
    if full:
        for pattern in [r"(?:₹|inr)\s*[\d,]+k?", r"\b20\d\d\b", r"\b\d+ days?\b"]:
            tail = re.sub(pattern, "", tail, count=1)
    if re.search(r"[\d₹]", tail):
        raise ValueError("Unsupported or conflicting quantities.")
    enquiry = bool(re.search("enquir|inquir|outreach|email", q))
    cv = bool(re.search(r"\b(cv|resume|résumé)s?\b", q))
    if cv and enquiry:
        raise ValueError(CHOICE)
    if enquiry or cv:
        pending = [p for p in pending if p != "draft"]
        base["steps"] = ["find", "cv" if cv else "draft"]
    if "draft" in base["steps"] and not base["spec"]["lookback"]:
        raise ValueError("Specify a company contact lookback in days before choosing enquiries.")
    base["spec"]["limit"] = base["capacity"]
    return Schedule.model_validate({**base, "pending": pending})


def propose(text, prior=None, edited=None):
    try:
        return describe(edited or parse(text, prior))
    except ValueError as error:
        return dict(
            question="Check time, fields and limit (1 to 20)."
            if hasattr(error, "errors")
            else str(error),
            rule=None,
            summary="",
        )
