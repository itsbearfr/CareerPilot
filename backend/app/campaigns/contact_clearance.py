"""Narrow per-company duplicate/opt-out preflight; never a background inbox monitor."""

import json
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.applications.domain import digest
from app.campaigns.authorization import require
from app.integrations.gmail_controlled_send import BASE, load_capability


def check_company(client, client_path, account, contact, *, now=None):
    now = now or datetime.now(UTC)
    domain = contact["company_domain"]
    require(bool(re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", domain)), "invalid_company_domain")
    require(contact["recipient"].endswith("@" + domain), "contact_domain_mismatch")
    require(
        contact.get("professional") is True and contact.get("source_evidence_sha256"),
        "public_professional_evidence_required",
    )

    def check(deadline):
        require(now <= deadline < now + timedelta(minutes=5), "contact_check_expired")

    approval = SimpleNamespace(account=account, check=check)
    cred = load_capability(client_path, approval, client, "readonly")
    # Any existing correspondence, draft, sent or scheduled record is a hold. This
    # avoids treating truncated snippets as a complete opt-out examination.
    query = "in:anywhere {from:(" + domain + ") to:(" + domain + ")}"
    with client.stream(
        "GET",
        BASE + "/messages",
        params={
            "q": query,
            "maxResults": 6,
            "includeSpamTrash": "true",
            "fields": "messages(id,threadId),nextPageToken,resultSizeEstimate",
        },
        headers={"Authorization": "Bearer " + cred.token},
        timeout=20,
        follow_redirects=False,
    ) as r:
        require(r.status_code == 200, "company_clearance_unavailable")
        data = bytearray()
        for chunk in r.iter_bytes():
            data.extend(chunk)
            require(len(data) <= 32768, "company_clearance_response_limit")
        found = json.loads(data)
    require(
        isinstance(found, dict) and isinstance(found.get("messages", []), list),
        "invalid_contact_response",
    )
    require(
        not found.get("nextPageToken")
        and not found.get("messages")
        and found.get("resultSizeEstimate", 0) == 0,
        "existing_company_correspondence_hold",
    )
    return {
        **contact,
        "checked_at": datetime.now(UTC).isoformat(),
        "opt_out": False,
        "clearance_scope": "exact_company_gmail_search_and_canonical_ledger",
        "query_sha256": digest(query),
        "matched_message_count": 0,
        "external_legacy_completeness_claimed": False,
    }
