"""Admission and provenance for private ranked searches. Never grants execution authority."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.campaigns.prospects import normalized_company
from app.opportunities.search import listing_contains, recommendation_conflicts, work_mode
from app.profiles.search import compensation, contains, role

POLICY = "search-5.1"
ALIASES = {
    "in": "india",
    "ind": "india",
    "us": "usa",
    "u.s.": "usa",
    "united states": "usa",
    "united states of america": "usa",
    "global": "worldwide",
    "anywhere": "worldwide",
}
ROLE = {"ai": "ai engineering", "backend": "backend development", "ml": "machine learning"}


def place(value):
    text = re.sub(r"\b(?:bangalore|bengaluru)\b", "bengaluru", str(value).casefold())
    return re.sub(r"\b(?:pink city|jaipur city|jaipur,? (?:rajasthan|rj))\b", "jaipur", text)


def country(value):
    text = str(value).strip().casefold()
    return ALIASES.get(text, text)


def options(values):
    if isinstance(values, str):
        values = re.split("[,;|]", values)
    if not isinstance(values, (tuple, list, set)):
        return set()
    return {
        country(x)
        for x in values
        if isinstance(x, str) and country(x) not in {"", "unknown", "unspecified"}
    }


def date_value(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def decimal(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() and result >= 0 else None
    except InvalidOperation:
        return None


def pay(job, p):
    data = job.get("compensation")
    if str(job.get("stipend")).strip().lower() == "unpaid" or not isinstance(data, dict):
        return compensation(job, p)
    if not any(k in data for k in ("min", "max", "minimum", "maximum")):
        return compensation(job, p)
    low = decimal(data.get("min", data.get("minimum")))
    high = decimal(data.get("max", data.get("maximum")))
    if low is None or high is None or high < low:
        return p.unknown_pay, "invalid_range"
    if high == 0:
        return compensation(dict(job, stipend="unpaid"), p)
    if p.amount is not None:
        if data.get("currency") != p.currency or data.get("period") != p.period:
            return p.unknown_pay, "incomparable"
        if high < p.amount:
            return "exclude", "below_minimum"
        if low < p.amount:
            return p.unknown_pay, "overlapping_range"
    if low == 0 and (p.unpaid != "include" or p.paid_only):
        return p.unknown_pay, "overlapping_range"
    return "include", "paid"


def pay_label(job):
    data = job.get("compensation")
    if not isinstance(data, dict):
        return str(job.get("stipend") or "unknown")[:120]
    amount = data.get("amount")
    if amount is None:
        low = data.get("min", data.get("minimum", "?"))
        amount = f"{low}–{data.get('max', data.get('maximum', '?'))}"
    return f"{amount} {data.get('currency') or '?'} / {data.get('period') or '?'}"[:120]


@dataclass
class Decision:
    blocked: list = field(default_factory=list)
    held: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    uncertain: bool = False

    def record(self, code, label, value, ok, source="listing", policy="review", *, positive=None):
        state = "pass" if ok else "conflict" if ok is False else "missing"
        reason = positive or label
        if ok is not True:
            reason = label if positive else label + (" conflict" if ok is False else " unknown")
            if ok is None:
                self.uncertain = True
            if ok is False or policy == "exclude":
                self.blocked.append(reason)
            elif policy != "include":
                self.held.append(reason)
        self.evidence.append(
            dict(
                code=code,
                state=state,
                source=source,
                reason=reason,
                value=str(value if value is not None else "unknown")[:180],
            )
        )

    @property
    def bucket(self):
        return "excluded" if self.blocked else "review" if self.held else "matches"


def wanted(title, terms):
    return role(title, [ROLE.get(s.casefold(), s) for s in terms])


def company_gate(history, company, now, since):
    # Only scoped trusted imports can supply a complete interval or an alias.
    aliases = history.get("aliases", {})
    key = aliases.get(company, company)
    entry = history.get("companies", {}).get(key, {})
    for hold in ("opt_out", "suppressed", "uncertain", "duplicate"):
        if entry.get(hold):
            return key, "held", hold.replace("_", " ")
    if not since:
        return key, None, None
    try:
        if any(
            e["kind"] in {"verified_sent", "delivered", "reply"}
            and since <= datetime.fromisoformat(e["at"]) <= now
            and aliases.get(e["company"], e["company"]) == key
            for e in entry.get("events", [])
        ):
            return key, "excluded", "Recently contacted (company or verified alias)"
        if (
            entry.get("complete") is True
            and datetime.fromisoformat(entry["from"]) <= since
            and datetime.fromisoformat(entry["until"]) >= now
        ):
            return key, None, None
    except (ValueError, TypeError, KeyError):
        pass
    return key, "held", "Missing or partial company contact history"


class Policy:
    def __init__(self, spec, facts, view, track, now, contacts):
        self.spec = spec
        self.prefs = None
        self.now = now
        self.track = track
        self.contacts = contacts
        self.years = {
            int(f.value) for f in facts if f.kind == "graduation_year" and f.value.isdigit()
        }
        self.permissions = set().union(
            *(options(f.value) for f in facts if f.kind == "work_permission")
        )
        self.windows = []
        if view and view.onboarding.origin != "demo":
            self.prefs = view.preferences
            self.windows = [w for w in view.windows if w.track == track and w.confirmed]
        self.excluded = {normalized_company(v) for v in spec.exclude}
        if self.prefs:
            self.excluded.update(normalized_company(v) for v in self.prefs.excluded_companies)
        self.after = date_value(spec.after)
        self.source_facts = [
            dict(kind=f.kind, source=f.source, id=f.id, status=f.status)
            for f in facts
            if f.kind in {"graduation_year", "work_permission", "project", "skill"}
            and hasattr(f, "status")
        ]

    def assess(self, j, doc):
        d = Decision()
        s, p = self.spec, self.prefs

        def check(key, label, value, ok, src="listing", mode=None):
            d.record(key, label, value, ok, src, mode or s.unknowns)

        def veto(key, label, src="listing"):
            d.record(key, label, label, False, src, positive=label)

        if j.get("closed") or j.get("link_status") in {"closed", "removed"}:
            veto("closed", "Closed")
        if j.get("stale"):
            d.record("stale", "Stale capture", j.get("observed_at"), None, positive="Stale capture")
            d.evidence[-1]["state"] = "stale"
        employer = normalized_company(j["company"])
        if employer in self.excluded:
            veto("employer.excluded", "Excluded company", "search or preferences")
        for conflict in recommendation_conflicts(j, self.track):
            veto("policy." + conflict, conflict, "application policy")
        if s.roles:
            check("role", "Role", j["title"], wanted(j["title"], s.roles))
        for term in s.required:
            if listing_contains(doc, term):
                check("term.required", "Required term", term, True)
            else:
                veto("term.missing", "Missing listing term " + term)
        for key, target in (
            ("work_mode", s.mode),
            ("industry", s.industry),
            ("company_type", s.employer_type),
        ):
            if target:
                actual = work_mode(j) if key == "work_mode" else j.get(key)
                check(
                    key,
                    key,
                    actual,
                    str(actual).casefold() == target.casefold()
                    if actual and actual != "unknown"
                    else None,
                )
        loc = place(j.get("location") or "")
        if s.locations:
            check(
                "location",
                "Location",
                loc,
                contains(loc, [place(x) for x in s.locations]) if loc else None,
            )
        if p:
            if wanted(j["title"], p.excluded_roles) or contains(
                loc, [place(x) for x in p.excluded_locations]
            ):
                veto("preferences.excluded", "Excluded role or location", "preferences")
            for k in p.required:
                value, ok = {
                    "roles": (j["title"], wanted(j["title"], p.target_roles)),
                    "locations": (loc, contains(loc, [place(x) for x in p.cities + p.countries])),
                    "modes": (work_mode(j), work_mode(j) in p.modes),
                    "companies": (
                        employer,
                        employer in map(normalized_company, p.preferred_companies),
                    ),
                    "duration": (
                        j.get("duration_months"),
                        j.get("duration_months") == p.duration_months,
                    ),
                    "technologies": (doc, contains(doc, p.technologies)),
                }[k]
                check(
                    "preferences." + k,
                    "Required " + k,
                    value,
                    ok if value and value != "unknown" else None,
                    "preferences",
                    "review",
                )
        if s.country or (p and p.geographic_restrictions):
            target = country(s.country)
            groups = [
                options(j.get(k))
                for k in (
                    "eligible_countries",
                    "countries",
                    "allowed_countries",
                    "remote_countries",
                )
            ]
            if work_mode(j) == "onsite":
                groups.append(options(j.get("work_country")))
            groups = [g for g in groups if g]
            if re.search(r"\b(?:us|usa|united states)[ -]only\b", doc + " " + loc, re.I):
                groups.append({"usa"})
            prohibited = options(j.get("excluded_countries"))
            permitted = all(target in g or "worldwide" in g for g in groups)
            ok = False if target in prohibited else permitted if groups else None
            label = ", ".join(sorted(set().union(*groups))) or "unspecified"
            if prohibited:
                label += " excluding " + ", ".join(sorted(prohibited))
            if s.country:
                check("country", "Country permission", label, ok)
            if p and p.geographic_restrictions:
                region = options(p.geographic_restrictions) - prohibited
                if target:
                    region &= {target}
                for group in groups:
                    if "worldwide" not in group:
                        region &= group
                allowed = False if not region else True if groups else None
                check(
                    "region",
                    "Geographic restrictions",
                    label,
                    allowed,
                    "listing and preferences",
                    "review",
                )
        year = s.graduate or (p.graduation_year if p else None)
        if len(self.years) > 1 or (year and self.years and year not in self.years):
            veto(
                "graduate.profile",
                "Confirmed graduation year conflicts with search",
                "confirmed profile",
            )
        year = next(iter(self.years), year)
        raw = j.get("graduates") or j.get("graduation_years")
        if year and (raw or s.graduate or (p and p.graduation_year)):
            years = {int(x) for x in raw if str(x).isdigit()} if isinstance(raw, list) else set()
            check(
                "graduate",
                "Graduation year",
                raw,
                year in years if years else None,
                "listing and confirmed profile" if self.years else "listing",
            )
        auth = options(j.get("work_authorization_required") or j.get("requires_work_permission"))
        if j.get("work_authorization") is False or j.get("work_authorization") in (
            "denied",
            "ineligible",
        ):
            veto("authorization.veto", "work_authorization")
        if s.authorization:
            if auth and country(s.authorization) not in auth:
                veto("authorization.region", "Work authorization region conflict")
            auth.add(country(s.authorization))
        if auth:
            known = self.permissions & {"india", "usa", "uk", "canada", "australia", *auth}
            check(
                "authorization",
                "Work authorization",
                sorted(auth),
                bool(known & auth) if known else None,
                "listing and confirmed profile",
                "review",
            )
        for policy, origin in [(s, "search"), (p, "preferences")]:
            if not policy or (
                policy.amount is None and not policy.paid_only and policy.unpaid == "include"
            ):
                continue
            action, why = pay(j, policy)
            ok = (
                True
                if why == "paid"
                else False
                if why in ("below_minimum", "unpaid") and action == "exclude"
                else None
            )
            d.record(
                "pay." + why,
                "Pay " + why,
                pay_label(j),
                ok,
                "listing and " + origin,
                action,
                positive="Pay requirement met",
            )
        months = j.get("duration_months")
        if s.minimum_months:
            check(
                "duration",
                "Duration",
                months,
                months >= s.minimum_months if type(months) in (float, int) else None,
            )
        if self.windows or s.available_from or s.available_until:
            start = date_value(j.get("start_date") or j.get("starts_at"))
            end = date_value(j.get("end_date") or j.get("ends_at"))
            possible = []
            for w in self.windows or [None]:
                lower = max(
                    filter(None, [date_value(s.available_from), w.start if w else None]),
                    default=None,
                )
                upper = min(
                    filter(None, [date_value(s.available_until), w.end if w else None]),
                    default=None,
                )
                tests = []
                if lower and upper and lower > upper:
                    tests.append(False)
                if w and w.locations:
                    tests.append(contains(loc, [place(x) for x in w.locations]) if loc else None)
                if w and w.max_hours_per_day:
                    hours = j.get("hours_per_day")
                    tests.append(
                        hours <= w.max_hours_per_day if type(hours) in (int, float) else None
                    )
                if lower:
                    tests.append(start >= lower if start else None)
                if upper:
                    tests.append(end <= upper if end else None)
                if w and w.duration_months:
                    tests.append(
                        months <= w.duration_months if type(months) in (float, int) else None
                    )
                if w and w.work_mode:
                    tests.append(
                        work_mode(j) == w.work_mode if work_mode(j) not in ("", "unknown") else None
                    )
                if w and w.max_hours_per_week:
                    hours = j.get("hours_per_week")
                    tests.append(
                        hours <= w.max_hours_per_week if type(hours) in (int, float) else None
                    )
                possible.append(False if False in tests else None if None in tests else True)
            check(
                "availability",
                "Availability",
                f"{start or '?'} to {end or '?'}",
                True if True in possible else None if None in possible else False,
                "listing and availability",
                "review",
            )
        for key, cutoff in (("posted_at", self.after), ("deadline", self.now.date())):
            value = j.get(key) or (j.get("application_deadline") if key == "deadline" else None)
            if not cutoff or (key == "deadline" and not value):
                continue
            stamp = date_value(value)
            check(key, key, value, stamp >= cutoff if stamp else None)
        if isinstance(self.contacts, dict) and (
            "companies" in self.contacts or "aliases" in self.contacts
        ):
            since = self.now - timedelta(days=s.lookback) if s.lookback else None
            _, bucket, reason = company_gate(self.contacts, employer, self.now, since)
            if bucket == "excluded":
                veto("contact.recent", reason, "workspace")
            elif bucket == "held":
                d.record(
                    "contact.missing" if s.lookback else "contact.hold",
                    reason,
                    None,
                    None,
                    "workspace",
                    "review",
                    positive=reason,
                )
        elif s.lookback:
            if self.contacts is None:
                d.record(
                    "contact.missing",
                    "Contact history unavailable",
                    None,
                    None,
                    "workspace",
                    positive="Unavailable",
                )
            elif employer in self.contacts and self.contacts[employer] >= self.now - timedelta(
                days=s.lookback
            ):
                veto("contact.recent", "Recently contacted", "workspace")
        return d
