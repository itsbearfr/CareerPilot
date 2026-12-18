"""Incremental official-site verification; imported addresses are never send authority.

Original contact records remain immutable. Evidence is stored in the existing PostgreSQL
planning state, with private durable request journals. No added table or runtime DDL grant.
"""

import json
import re
import time
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

from sqlalchemy import select

from app.applications.domain import ApplicationError, digest
from app.browser.inspection import robots_policy
from app.campaigns.authorization import require
from app.campaigns.contact_http import CanonicalRedirect, fetch
from app.campaigns.prospects import SERVICE
from app.models import RecruiterContact
from app.repositories.planning import state

HIRING = re.compile(r"^(careers?|jobs?|hr|recruit(?:ing|ment)?|talent|hiring)@", re.I)
TECH = re.compile(
    r"\b(?:artificial intelligence|machine learning|generative ai|software|saas|"
    r"robotics|computer vision|ai agents)\b",
    re.I,
)


def official(url, domain):
    try:
        p = urlsplit(url)
        port = p.port
    except ValueError:
        return False
    return (
        p.scheme == "https"
        and p.hostname in {domain, "www." + domain}
        and port in {None, 443}
        and not p.username
        and not p.password
        and not p.query
        and not p.fragment
        and len(url) <= 2000
        and not any(ord(c) <= 32 for c in url)
    )


def canonical_target(url, location, domain, *, policy=False):
    target = urljoin(url, location)
    require(location and official(target, domain), "unsafe_canonical_redirect")
    target = urlsplit(target)._replace(netloc=urlsplit(target).hostname).geturl()
    require(target != url, "canonical_redirect_loop")
    if policy:
        require(urlsplit(target).path == "/robots.txt", "robots_redirect_path_changed")
    return target


def follow_link(raw, url, domain):
    links = [urljoin(url, h) for h in Document(raw.decode("utf-8", errors="replace")).links]
    candidates = [
        u
        for u in dict.fromkeys(links)
        if u != url
        and official(u, domain)
        and urlsplit(u).netloc == urlsplit(url).netloc
        and re.search(r"career|contact|join|jobs", urlsplit(u).path, re.I)
    ]
    # A generic contact footer must not displace an explicitly published careers page.
    return next(
        iter(
            sorted(
                candidates,
                key=lambda u: 0 if re.search(r"career|jobs|join", urlsplit(u).path, re.I) else 1,
            )
        ),
        None,
    )


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.parts, self.links, self.emails = [], [], []
        self.hidden = 0
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in {"script", "style", "template"}:
            self.hidden += 1
        if tag == "a" and not self.hidden:
            href = a.get("href", "")
            if href[:7].casefold() == "mailto:":
                self.emails.append(href[7:].split("?")[0].casefold())
            elif href:
                self.links.append(href)

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, text):
        if not self.hidden:
            self.parts.append(text)

    @property
    def text(self):
        return " ".join(" ".join(self.parts).split())


def evidence(contact, url, body, config, now):
    domain = contact.email.rsplit("@", 1)[1]
    require(official(url, domain), "official_contact_domain_required")
    page = Document(body.decode("utf-8", errors="replace"))
    text = page.text
    require(
        not re.search(
            r"(?:automated access|scraping|bots).{0,35}(?:prohibited|not permitted|forbidden)|"
            r"(?:prohibit|forbid).{0,35}(?:scraping|automated access)",
            text,
            re.I,
        ),
        "automated_access_restricted",
    )
    visible = {e.casefold() for e in re.findall(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", text)}
    require(
        contact.email in visible and contact.email in page.emails,
        "exact_visible_and_mailto_required",
    )
    require(HIRING.match(contact.email), "professional_purpose_requires_manual_evidence")
    require(
        re.search(r"career|join our team|hiring|recruit|job|talent", text, re.I),
        "hiring_context_required",
    )
    require(
        not re.search(
            r"application fee|paid training|pay.{0,20}(?:registration|training|placement)",
            text,
            re.I,
        ),
        "candidate_fee_review_required",
    )
    terms = list(dict.fromkeys(m[0].lower() for m in TECH.finditer(text)))
    require(terms, "company_technical_relevance_unverified")
    facts = config.get("profile", {}).get("candidate", {}).get("skills", {})
    require(facts.get("status") == "verified", "verified_skills_required")
    # Word boundaries avoid matching SQL inside NoSQL or unrelated substrings.
    skills = [
        x
        for x in facts.get("value", [])
        if re.search(r"(?<!\w)" + re.escape(x) + r"(?!\w)", text, re.I)
    ]
    require(skills, "specific_candidate_alignment_unverified")
    originals = [x["row"] for x in contact.details.get("source_imports", {}).values()]
    company = contact.details.get("prospect", {}).get("company") or (
        originals[0]["original"]["company"] if originals else domain
    )
    require(
        len(company) <= 150 and not any(x in company for x in "\r\n"),
        "company_identity_review_required",
    )
    return {
        "status": "verified",
        "observed_at": now.isoformat(),
        "contact_sha256": digest([contact.id, contact.email, contact.company_key]),
        "professional_verification": {
            "current": True,
            "source_url": url,
            "evidence_sha256": digest(body.hex()),
            "observed_at": now.isoformat(),
            "purpose": "hiring_inbox",
            "method": "bounded_official_visible_mailto_match",
        },
        "prospect": {
            "company": company,
            "relevance_sentence": "Your official website describes work in "
            + ", ".join(terms[:2])
            + ", which aligns with my technical interests.",
            "relevance_evidence_sha256": digest([url, body.hex()]),
            "relevant_candidate_skills": skills[:3],
            "startup": None,
            "funding_stage": None,
            "location": "Jaipur, Rajasthan" if re.search(r"\bJaipur\b", text, re.I) else None,
            "vacancy_status": "Company enquiry; no internship vacancy inferred",
            "candidate_fee": None,
            "eligibility_conflict": False,
        },
    }


def effective(contacts, records):
    result = []
    for c in contacts:
        e = records.get(c.id, {})
        if e.get("status") == "verified" and e.get("contact_sha256") == digest(
            [c.id, c.email, c.company_key]
        ):
            result.append(
                SimpleNamespace(
                    id=c.id,
                    email=c.email,
                    company_key=c.company_key,
                    opted_out=c.opted_out,
                    verified=True,
                    details={
                        **c.details,
                        "professional_verification": e["professional_verification"],
                        "prospect": e["prospect"],
                    },
                )
            )
        else:
            result.append(c)
    return result


class Reads:
    def __init__(self, directory, *, fetch=None, sleep=time.sleep, authorize=lambda: None):
        self.path = Path(directory) / (str(uuid4()) + ".json")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.journal, self.last, self.fetch_override, self.sleep = [], {}, fetch, sleep
        self.policies = {}
        self.authorize = authorize

    def can_start_contact(self):
        # A new company needs at least its policy and one document request. Do not
        # turn an untouched company into a 24-hour failure when another used the budget.
        return len(self.journal) <= 4

    def get(self, url, *, interval=3):
        require(len(self.journal) < 6, "contact_batch_get_limit")
        host = urlsplit(url).hostname
        require(
            sum(urlsplit(r["url"]).hostname == host for r in self.journal) < 3, "contact_host_limit"
        )
        rate_key = host.removeprefix("www.")
        self.sleep(max(0, self.last.get(rate_key, -1e9) + max(3, interval) - time.monotonic()))
        self.authorize()
        self.last[rate_key] = time.monotonic()
        rec = {"url": url, "at": datetime.now(UTC).isoformat(), "status": "intent"}
        self.journal.append(rec)
        self.save()  # Crash never loses the request intent.
        try:
            raw, _ = (self.fetch_override or fetch)(url, 10)
            require(len(raw) <= 2_097_152, "contact_body_limit")
            rec.update(status="complete", body_sha256=digest(raw.hex()))
            return raw
        except CanonicalRedirect:
            rec.update(status="redirect", reason="permanent_canonical_redirect")
            raise
        except Exception as exc:
            rec.update(
                status="failed",
                reason=str(exc) if re.fullmatch(r"[a-z_0-9]+", str(exc)) else type(exc).__name__,
            )
            raise
        finally:
            self.save()

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.journal, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def policy(self, url, domain):
        policy_url = "https://" + urlsplit(url).netloc + "/robots.txt"
        try:
            body = self.get(policy_url)
        except CanonicalRedirect as redirect:
            policy_url = canonical_target(policy_url, redirect.location, domain, policy=True)
            # One hop only. A second redirect remains a hold, not a loop or guessed URL.
            body = self.get(policy_url, interval=10)
        p = urlsplit(url)
        self.policies[urlsplit(policy_url).netloc] = body
        canonical = "https://" + urlsplit(policy_url).netloc + (p.path or "/")
        return body, canonical

    def document(self, url, policy, domain):
        policy = self.policies.get(urlsplit(url).netloc, policy)
        for attempt in range(2):
            allowed, interval = robots_policy(policy, url)
            require(allowed, "robots_denied")
            try:
                return self.get(url, interval=interval), url
            except CanonicalRedirect as redirect:
                require(attempt == 0, "canonical_redirect_limit")
                target = canonical_target(url, redirect.location, domain)
                if urlsplit(target).netloc != urlsplit(url).netloc:
                    # Only the already validated apex/www canonical redirect is
                    # allowed. Fetch that host's policy before its document, using
                    # the SAME request, rate and timeout budgets. No denial fallback.
                    policy, policy_target = self.policy(target, domain)
                    require(
                        urlsplit(policy_target).netloc == urlsplit(target).netloc,
                        "redirect_host_policy_unverified",
                    )
                url = target


def select_due(contacts, records, now, *, excluded_domains=()):
    """Pick bounded work, including the old reader's redirect backlog, without clearing holds."""
    due = []
    for c in contacts:
        old = records.get(c.id, {})
        local, domain = c.email.rsplit("@", 1)
        if (
            c.opted_out
            or SERVICE.search(local)
            or not HIRING.match(c.email)
            or old.get("restricted")
            or domain.casefold() in excluded_domains
        ):
            continue
        stamp = old.get("observed_at") or c.details.get("professional_verification", {}).get(
            "observed_at"
        )
        if stamp:
            try:
                observed = datetime.fromisoformat(stamp)
                if observed.tzinfo is None or now - observed < timedelta(days=1):
                    continue
            except (TypeError, ValueError):
                continue  # Malformed freshness is not authority, nor a batch-wide failure.
        verified_overlay = (
            old
            if (
                old.get("status") == "verified"
                and old.get("contact_sha256") == digest([c.id, c.email, c.company_key])
            )
            else {}
        )
        urls = [v["row"].get("website") for v in c.details.get("source_imports", {}).values()]
        urls = [
            verified_overlay.get("professional_verification", {}).get("source_url"),
            c.details.get("professional_verification", {}).get("source_url"),
            *urls,
        ]
        urls = [u for u in urls if u and official(u, domain)]
        if urls:
            location = (
                verified_overlay.get("prospect", {}).get("location")
                or c.details.get("prospect", {}).get("location")
                or ""
            )
            priority = 0 if "jaipur" in location.casefold() else 1
            # Refresh an evidence-backed, uncontacted lead before more unseen imports.
            # This only orders inspection; old evidence never becomes fresh authority.
            known_source = bool(verified_overlay) or (
                c.verified and bool(c.details.get("professional_verification", {}).get("current"))
            )
            recovery = (
                0
                if known_source
                or (
                    old.get("status") == "held"
                    and old.get("reason")
                    in {
                        "http_301",
                        "http_308",
                        "redirect_host_policy_unverified",
                        "contact_batch_get_limit",
                    }
                )
                else 1
            )
            due.append((priority, recovery, stamp or "", c.id, c, urls[0]))
    selected, domains = [], set()
    for _, _, _, _, c, url in sorted(due):
        domain = c.email.split("@")[1]
        if domain not in domains:
            selected.append((c, url))
            domains.add(domain)
        if len(selected) == 2:
            break
    return selected


def verify_window(host, *, reads=None, now=None):
    """One shared bounded batch per hour, for scheduled and explicit chat requests.

    Claim before network; a crash consumes this window, not permission to retry.
    Legacy cycle evidence seeds the cooldown when first activating this guard.
    Callers hold the existing hourly advisory lock throughout verification.
    """
    from app.applications.production import BUDGET
    from app.campaigns.store import authority

    now = now or datetime.now(UTC)
    with host.sessions.begin() as s:
        authority(s, BUDGET, "discover", now)
        row = state(s)
        previous = row.data.get("contact_verification_window", {})
        stamps = [previous.get("started_at")]
        for report in [] if previous else row.data.get("operational_reports", [])[-2:]:
            check = report.get("contact_verification", {})
            if check.get("checked", 0) or check.get("requests", 0):
                stamps.append(report.get("at"))
        for stamp in filter(None, stamps):
            try:
                at = datetime.fromisoformat(stamp)
                require(at.tzinfo is not None, "verification_window_invalid")
            except (TypeError, ValueError):
                return {"status": "held", "reason": "verification_window_invalid", "requests": 0}
            period = now.replace(minute=0, second=0, microsecond=0)
            if at >= period:
                return {
                    "status": "deferred",
                    "reason": "verification_hourly_budget_used",
                    "next_check_at": (
                        max(at, period).replace(minute=0, second=0, microsecond=0)
                        + timedelta(hours=1)
                    ).isoformat(),
                    "requests": 0,
                }
        window = {"started_at": now.isoformat(), "status": "in_progress"}
        row.data = {**row.data, "contact_verification_window": window}
        row.version += 1
    result = verify_next(host, reads=reads, now=now)
    with host.sessions.begin() as s:
        row = state(s)
        row.data = {
            **row.data,
            "contact_verification_window": {**window, "status": "complete", "result": result},
        }
        row.version += 1
    return result


def verify_next(host, *, reads=None, now=None):
    now = now or datetime.now(UTC)
    with host.sessions() as s:
        contacts = list(s.scalars(select(RecruiterContact)))
        records = state(s).data.get("contact_verification", {})
    from app.outreach.execution_models import Operation

    with host.outreach_sessions() as s:
        # Accepted, pending, uncertain and failed operations all remain duplicate
        # holds. Contact refresh cannot reopen an existing operation or consume its slot.
        excluded = {
            str(r.data.get("package", {}).get("company_domain", "")).casefold()
            for r in s.scalars(select(Operation))
        }
    selected = select_due(contacts, records, now, excluded_domains=excluded)

    def authorized():
        from app.applications.production import BUDGET
        from app.campaigns.store import authority

        with host.sessions() as s:
            authority(s, BUDGET, "discover", datetime.now(UTC))

    reads = reads or Reads(
        Path(__file__).resolve().parents[3] / "private/contact_verification", authorize=authorized
    )
    outcomes, deferred = [], 0
    for c, url in selected:
        if not reads.can_start_contact():
            deferred += 1
            continue  # No request/attempt: retain the original status and timestamp.
        # Persist before network: an interrupted contact waits rather than replaying immediately.
        item = {"status": "in_progress", "observed_at": now.isoformat()}
        with host.sessions.begin() as s:
            row = state(s)
            row.data = {
                **row.data,
                "contact_verification": {**row.data.get("contact_verification", {}), c.id: item},
            }
            row.version += 1
        try:
            domain = c.email.split("@")[1]
            policy, url = reads.policy(url, domain)
            raw, url = reads.document(url, policy, domain)
            try:
                item = evidence(c, url, raw, host.config, now)
            except ApplicationError as problem:
                if str(problem) in {"automated_access_restricted", "candidate_fee_review_required"}:
                    raise
                follow = follow_link(raw, url, domain)
                if follow is None:
                    raise problem
                raw, follow = reads.document(follow, policy, domain)
                item = evidence(c, follow, raw, host.config, now)
        except Exception as exc:
            reason = str(exc)
            item = {
                "status": "held",
                "observed_at": now.isoformat(),
                "reason": reason if re.fullmatch(r"[a-z_0-9]+", reason) else type(exc).__name__,
                "restricted": reason
                in {
                    "robots_denied",
                    "automated_access_restricted",
                    "http_401",
                    "http_403",
                    "http_451",
                },
            }
        with host.sessions.begin() as s:
            row = state(s)
            row.data = {
                **row.data,
                "contact_verification": {**row.data.get("contact_verification", {}), c.id: item},
            }
            row.version += 1
        outcomes.append({"contact_id": c.id, "status": item["status"]})
    return {
        "status": "complete",
        "checked": len(outcomes),
        "deferred": deferred,
        "verified": sum(x["status"] == "verified" for x in outcomes),
        "requests": len(reads.journal),
        "outcomes": outcomes,
    }
