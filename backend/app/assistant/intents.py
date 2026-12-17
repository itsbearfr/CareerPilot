"""Small deterministic chat routes. Source documents never become commands."""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit


def intent(question):
    q = question.casefold().strip()
    action = re.match(
        r"^(?:please\s+|can you\s+|could you\s+)?send\s+(?:(\d+)\s+)?"
        r"(?:verified\s+|personalized\s+|internship\s+)*"
        r"(?:emails?|mails?|enquir(?:y|ies))\b",
        q,
    )
    if action:
        count = int(action[1]) if action[1] else 1
        tail = q[action.end() :].strip().strip(".!?")
        target = re.sub(r"^(?:to|for)\s+", "", tail)
        target = (
            ""
            if target
            in {
                "",
                "with my resume",
                "with my résumé",
                "to verified companies",
                "verified companies",
            }
            else target
        )
        return {"kind": "send", "count": count, "target": target}
    if re.search(
        r"\b(?:what is|what are|explain|difference between|teach me|"
        r"how (?:do|can|should) i|help me (?:prepare|learn|improve))\b",
        q,
    ) and not re.search(r"\b(?:sent|outreach|follow.?up|budget|emails?|mails?)\b", q):
        return {"kind": "conversation"}
    if re.search(
        r"\b(?:updates?|status|happened|sent|repl(?:y|ies|ied)|follow.?up|"
        r"interviews?|assessments?|budget|catch me up|email activity)\b",
        q,
    ):
        return {"kind": "updates"}
    if re.search(
        r"intern|opportunit|companies|startups?|vacanc|manually apply|"
        r"open portals?|portals? (?:are )?open|application links?",
        q,
    ):
        return {"kind": "opportunities"}
    if re.fullmatch(r"(?:hi|hello|hey|help|what can you do)[.!?]*", q):
        return {"kind": "help"}
    return {"kind": "conversation"}


def opportunity_answer(catalog, question, *, now=None):
    """Captured links with freshness, not a claim that every portal is open/eligible."""
    from app.assistant.retrieval import words
    from app.dashboard.product import jobs

    now = now or datetime.now(UTC)
    terms = words(question)
    choices = []
    for job in jobs(catalog):
        if not job.get("relevant") or job.get("eligibility") == "ineligible":
            continue
        url = job.get("application_url", "")
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            continue
        if re.search(r"jaipur|rajasthan", question, re.I) and not re.search(
            r"jaipur|rajasthan", job.get("location") or "", re.I
        ):
            continue
        if job.get("closed") or job.get("link_status") in {"closed", "removed"}:
            continue
        try:
            observed = datetime.fromisoformat(job.get("observed_at", "").replace("Z", "+00:00"))
            fresh = observed.tzinfo is not None and timedelta(0) <= now - observed <= timedelta(
                hours=24
            )
        except (TypeError, ValueError):
            fresh = False
        policies = [m.get("application_policy", {}) for m in job.get("matching", [])]
        gaps = sorted({str(g) for p in policies for g in p.get("information_gaps", [])})
        item = {
            k: job.get(k)
            for k in ("company", "title", "location", "application_url", "observed_at")
        }
        item.update(
            eligibility=job.get("eligibility", "unconfirmed"),
            requirements_to_check=gaps[:4],
            freshness="seen_within_24_hours" if fresh else "recheck_required",
            application_route="Open employer page and apply yourself; no portal action performed",
            open_status="Recently listed; check employer page"
            if fresh
            else "Current opening unverified",
        )
        relevance = len(
            terms & words(" ".join(str(job.get(k, "")) for k in ("company", "title", "location")))
        )
        choices.append(
            ((relevance, fresh, max((p.get("score", 0) for p in policies), default=0)), item)
        )
    choices.sort(key=lambda pair: pair[0], reverse=True)
    result = [item for _, item in choices[:8]]
    return {
        "mode": "catalog_query",
        "opportunities": result,
        "text": (
            "Here are relevant captured opportunities with application links. "
            "Check the employer page for current availability and the "
            "requirements shown below."
        )
        if result
        else (
            "I don’t have a matching verified-source listing in the current "
            "catalog. Try a broader role or location; hourly discovery will keep "
            "adding openings."
        ),
        "sources": [
            {"id": "catalog", "url": "/api/product", "title": "CareerPilot saved discovery records"}
        ],
        "live_portal_inspected": False,
    }
