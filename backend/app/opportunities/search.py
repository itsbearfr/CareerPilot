"""Deterministic filters and comparison keys; preserve intentional legacy caller modes."""

import math
import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from app.matching.application_policy import assess
from app.opportunities.identity import identify
from app.opportunities.schemas import OpportunityQuery, QueryResult, SavedState

# Deterministic search vocabulary. Only the typed question can introduce a constraint.
SKILL = re.compile(
    r"(?<!\w)(?:python|javascript|typescript|java|sql|react|pytorch|tensorflow|fastapi|"
    r"django|flask|node\.js|c\+\+|c#|rust|golang|ruby|kotlin|scala|swift|r)(?!\w)",
    re.I,
)
BLOCKED_PORTAL_ROUTES = frozenset({"hold_uncertain", "restricted_skip"})
INCOMPATIBLE_DRAFT_PORTAL_ROUTES = BLOCKED_PORTAL_ROUTES | {"portal_only"}


def portal_route_name(job: dict) -> str:
    return str((job.get("portal_route") or {}).get("route") or "")


def draft_route_blocked(job: dict) -> bool:
    return (
        job.get("route") in {"portal_only", "unverified"}
        or portal_route_name(job) in INCOMPATIBLE_DRAFT_PORTAL_ROUTES
    )


def explicit_terms(text):
    modes = list(
        dict.fromkeys(
            m.replace("-", "").casefold()
            for m in re.findall(r"\b(?:remote|hybrid|on-?site)\b", text, re.I)
        )
    )
    skills = list(dict.fromkeys(m.casefold() for m in SKILL.findall(text)))
    return modes, skills


def listing_text(job):
    skills = job.get("required_skills") or job.get("skills") or []
    return " ".join(
        (
            job["title"],
            job.get("description") or "",
            " ".join(skills) if isinstance(skills, list) else str(skills),
        )
    )


def listing_contains(text, term):
    value = " ".join(text.casefold().split())
    needle = " ".join(term.casefold().split())
    return bool(needle and re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", value))


def work_mode(job):
    return (job.get("work_mode") or "").casefold().replace("on-site", "onsite")


def words(text):
    return set(re.findall(r"[a-z][a-z0-9+#.]{1,}", text.casefold()))


def matching_for(job: dict, track: str) -> dict | None:
    return next((m for m in job.get("matching", []) if m["track"] == track), None)


def policy_for(job: dict, track: str) -> dict:
    return (matching_for(job, track) or {}).get("application_policy", {})


def recommendation_conflicts(job: dict, track: str) -> list[str]:
    """Read the selected track's policy even for unprojected catalogue rows."""
    matches = job.get("matching") or []
    selected = [m for m in matches if m.get("track") == track]
    conflicts = set()
    # If the requested track is absent, only veto when every known track conflicts.
    for match in selected or matches:
        policy = match.get("application_policy") or {}
        reasons = set(policy.get("hard_conflicts", []))
        if match.get("categories"):
            reasons.update(assess(match["categories"])["hard_conflicts"])
        if not reasons and policy.get("eligibility") == "ineligible":
            reasons.add("Recorded ineligible")
        if not selected and not reasons:
            conflicts.clear()
            break
        conflicts.update(reasons)
    if not conflicts and job.get("eligibility") == "ineligible":
        conflicts.add("Recorded ineligible")
    return sorted(conflicts)


def campaign_policy(matching: dict) -> dict:
    """Legacy admission interpretation; execution blockers/authority remain independent."""
    decision = matching["application_policy"]
    return {
        **decision,
        "score": matching.get("alignment_score", 0),
        "eligibility": "ineligible" if decision["hard_conflicts"] else "eligible",
    }


def fresh(job: dict, now: datetime) -> bool:
    try:
        observed = datetime.fromisoformat(job.get("observed_at", "").replace("Z", "+00:00"))
        return observed.tzinfo is not None and timedelta(0) <= now - observed <= timedelta(hours=24)
    except (TypeError, ValueError):
        return False


def lexical_score(job: dict, terms: set[str]) -> int:
    return len(
        terms & words(" ".join(str(job.get(k, "")) for k in ("company", "title", "location")))
    )


def preparation_order(job: dict, track: str) -> tuple[bool, float]:
    policy = policy_for(job, track)
    return bool(policy.get("preparation_permitted")), policy.get("score") or 0


def query_projected(
    rows: list[dict],
    query: OpportunityQuery,
    *,
    state: SavedState,
    now: datetime,
    order_by=None,
) -> QueryResult:
    browser = query.view in {"product", "workspace"}
    conversational = query.view in {"chat", "fallback"}
    terms = words(query.text)
    modes, skills = explicit_terms(query.text) if conversational else ([], [])
    selected = []
    for job in rows:
        if not job.get("relevant"):
            continue
        policy = policy_for(job, query.track)
        if query.scope == "dismissed":
            if job["key"] not in state.dismissed:
                continue
        elif query.scope != "all":
            if job["key"] in state.dismissed or (
                query.scope == "saved" and job["key"] not in state.saved
            ):
                continue
        if any(
            value.strip().lower() not in (job.get(field) or "").lower()
            for field, value in (
                ("company", query.company),
                ("title", query.role),
                ("location", query.location),
            )
        ):
            continue
        if (
            query.view == "workspace"
            and query.text.strip().lower()
            not in " ".join(job.get(k) or "" for k in ("company", "title", "location")).lower()
        ):
            continue
        if query.eligibility and policy.get("eligibility") != query.eligibility.strip().lower():
            continue
        if query.min_score is not None and (policy.get("score") or 0) < query.min_score:
            continue
        if any(
            value and (job.get(field) or "unknown") != value.strip().lower()
            for field, value in (("work_mode", query.work_mode), ("stipend", query.stipend))
        ):
            continue
        duration = job.get("duration_months")
        if query.duration and str(duration if duration is not None else "unknown") != (
            query.duration.strip().lower()
        ):
            continue
        if conversational:
            # Unqualified legacy chat is a lexical browse. An explicit mode narrows it.
            if modes and (
                work_mode(job) not in modes
                or any(not listing_contains(listing_text(job), skill) for skill in skills)
            ):
                continue
            if job.get("eligibility") == "ineligible" or (
                "track" in query.model_fields_set and recommendation_conflicts(job, query.track)
            ):
                continue
            if re.search(r"jaipur|rajasthan", query.text, re.I) and not re.search(
                r"jaipur|rajasthan", job.get("location") or "", re.I
            ):
                continue
        if query.view == "chat":
            parsed = urlsplit(job.get("application_url", ""))
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
            ):
                continue
            if job.get("closed") or job.get("link_status") in {"closed", "removed"}:
                continue
        if query.view == "planning" and (
            not policy.get("preparation_permitted")
            or portal_route_name(job) in BLOCKED_PORTAL_ROUTES
        ):
            continue
        selected.append(job)
    # Python's stable sort retains captured catalogue order for equal legacy scores.
    if browser:
        selected.sort(key=lambda j: preparation_order(j, query.track), reverse=True)
    elif conversational:

        def order(job):
            score = lexical_score(job, terms)
            if query.view == "fallback":
                return (score,)
            policies = [m.get("application_policy", {}) for m in job.get("matching", [])]
            return score, fresh(job, now), max((p.get("score", 0) for p in policies), default=0)

        selected.sort(key=order, reverse=True)
    if order_by is not None:
        selected.sort(key=order_by)
    total = len(selected)
    size = query.page_size or max(1, total)
    pages = max(1, math.ceil(total / size))
    page = min(query.page, pages)
    items = selected[(page - 1) * size : page * size]
    return QueryResult(items, tuple(identify(j) for j in items), total, page, pages)
