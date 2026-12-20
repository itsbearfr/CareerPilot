"""Small deterministic chat routes. Source documents never become commands."""

import re
from datetime import UTC, datetime

from app.opportunities.service import chat_opportunities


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


def opportunity_answer(catalog, question, *, now=None, track=None):
    """Captured links with freshness, not a claim that every portal is open/eligible."""
    result = chat_opportunities(catalog, question, now or datetime.now(UTC), track=track)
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
