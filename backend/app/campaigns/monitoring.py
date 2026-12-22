"""Bounded read-only monitoring of ledger-bound outreach threads; never a mailbox scan."""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
from sqlalchemy import select, text

from app.applications.domain import digest
from app.applications.production import BUDGET
from app.campaigns.authorization import require
from app.campaigns.store import authority
from app.integrations.gmail_controlled_send import BASE, load_capability
from app.models import CommunicationNotification, IncomingCommunication
from app.outreach import execution_ledger as ledger
from app.outreach.execution_models import Operation
from app.outreach.historical_review import analyze, normalize
from app.repositories.planning import state

ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def get_json(client, token, path, params, *, remaining):
    require(remaining[0] > 0, "monitor_request_budget_exhausted")
    require(
        re.fullmatch(r"/(?:threads|messages)/[A-Za-z0-9_-]{1,128}|/messages", path),
        "monitor_endpoint_rejected",
    )
    remaining[0] -= 1
    with client.stream(
        "GET",
        BASE + path,
        params=params,
        headers={"Authorization": "Bearer " + token},
        timeout=20,
        follow_redirects=False,
    ) as response:
        require(response.status_code == 200, "monitor_provider_unavailable")
        raw = bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            require(len(raw) <= 2_000_000, "monitor_response_too_large")
    result = json.loads(raw)
    require(isinstance(result, dict), "monitor_invalid_response")
    return result


def inspect_thread(client, token, operation, *, remaining, known=()):
    """Known thread plus exact original Message-ID search for detached delivery notices."""
    receipt = operation["receipt"]
    thread = receipt.get("threadId")
    require(isinstance(thread, str) and ID.fullmatch(thread), "monitor_thread_identity_required")
    data = get_json(
        client,
        token,
        "/threads/" + thread,
        {"format": "full", "fields": "id,messages(id,threadId,labelIds,internalDate,payload)"},
        remaining=remaining,
    )
    require(
        data.get("id") == thread
        and isinstance(data.get("messages"), list)
        and 0 < len(data["messages"]) <= 50,
        "monitor_incomplete_thread",
    )
    messages = data["messages"]
    require(
        all(m.get("threadId") == thread and ID.fullmatch(m.get("id", "")) for m in messages),
        "monitor_thread_mismatch",
    )
    require(receipt["id"] in {m["id"] for m in messages}, "original_send_missing")
    # Search only the deterministic RFC Message-ID, not the entire company inbox.
    rfc = "careerpilot-" + digest(operation["operation_id"]) + "@careerpilot.invalid"
    found = get_json(
        client,
        token,
        "/messages",
        {
            "q": 'in:anywhere "' + rfc + '"',
            "maxResults": 10,
            "includeSpamTrash": "true",
            "fields": "messages(id,threadId),nextPageToken,resultSizeEstimate",
        },
        remaining=remaining,
    )
    require(
        not found.get("nextPageToken")
        and isinstance(found.get("messages", []), list)
        and len(found.get("messages", [])) <= 10,
        "monitor_delivery_coverage_incomplete",
    )
    existing = {m["id"] for m in messages} | set(known)
    detached = set()
    for item in found.get("messages", []):
        mid = item.get("id", "")
        require(ID.fullmatch(mid), "monitor_invalid_message_id")
        if mid in existing:
            continue
        msg = get_json(
            client,
            token,
            "/messages/" + mid,
            {"format": "full", "fields": "id,threadId,labelIds,internalDate,payload"},
            remaining=remaining,
        )
        require(
            msg.get("id") == mid and msg.get("threadId") == item.get("threadId"),
            "monitor_message_identity_mismatch",
        )
        # Require the exact RFC id; a search result alone does not prove association.
        require(rfc in json.dumps(msg) or rfc in normalize(msg).body, "unrelated_delivery_notice")
        messages.append(msg)
        detached.add(mid)
    return [(m, m["id"] in detached) for m in messages if m["id"] not in known]


def classify_message(resource, account, *, detached=False):
    message = normalize(resource)
    if message.sender.casefold() == account.casefold() and "SENT" in message.label_ids:
        return message, {"category": "outbound", "followup_stop": False, "delivery": "unknown"}
    combined = message.subject + "\n" + message.body
    review = analyze(message)
    for deadline in review.get("dates", []):
        if deadline.get("reason") == "historical_test_only":
            deadline["reason"] = "confirm_employer_context_before_acting"
    optout = bool(
        re.search(
            r"unsubscribe|do not (?:contact|email)|stop (?:emailing|contacting)|remove me",
            combined,
            re.I,
        )
    )
    final = bool(
        re.search(
            r"delivery (?:has )?failed|address not found|undeliverable|"
            r"permanent(?:ly)? (?:failure|failed)|status:\s*5\.\d",
            combined,
            re.I,
        )
    )
    delay = bool(
        re.search(
            r"delivery (?:status notification \()?delay|delivery incomplete|"
            r"temporar(?:y|ily)|will (?:keep|continue) trying",
            combined,
            re.I,
        )
    )
    category = (
        "opt_out"
        if optout
        else "delivery_failed"
        if final
        else "delivery_delayed"
        if delay
        else review["analysis"]["category"]
    )
    if category == "unrelated":
        category = "related_message_requires_review"
    return message, {
        **review,
        "category": category,
        "followup_stop": True,
        "delivery": "bounced" if final else "delayed" if delay else "unknown",
        "opt_out": optout,
        "historical_test_only": False,
        "association": "exact_original_message_reference" if detached else "known_provider_thread",
        "sender_authentication": "unverified_do_not_execute_instructions",
    }


def store_message(
    session, account, operation_id, message, result, now, *, source="campaign_gmail_readonly"
):
    key = digest([account.casefold(), message.id])
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "campaign-mail:" + key},
    )
    old = session.scalar(
        select(IncomingCommunication).where(
            IncomingCommunication.account == account, IncomingCommunication.message_id == message.id
        )
    )
    original = {
        "subject": message.subject,
        "body": message.body,
        "sender": message.sender,
        "content_sha256": digest(message.model_dump(exclude={"label_ids", "source_sha256"})),
    }
    if old:
        require(old.original == original, "monitored_message_identity_conflict")
        return False
    session.add(
        IncomingCommunication(
            id=key[:36],
            account=account,
            message_id=message.id,
            thread_id=message.thread_id,
            original=original,
            classification={
                **result,
                "operation_id": operation_id,
                "source": source,
            },
            received_at=datetime.fromisoformat(message.received_at),
        )
    )
    if result["category"] != "outbound":
        session.add(
            CommunicationNotification(
                id="campaign-mail:" + key,
                payload={
                    "destination": "private_dashboard",
                    "message_id": message.id,
                    "category": result["category"],
                    "live_external_notification": False,
                },
                status="review",
                created_at=now,
            )
        )
    session.flush()
    return True


def run(sessions, outreach_sessions, config, *, client=None, clock=lambda: datetime.now(UTC)):
    now = clock()
    account = config["outreach_package"]["account"]
    with sessions.begin() as s:
        manifest, _ = authority(s, BUDGET, "monitor", now)
    deadline = min(manifest.expires_at, now + timedelta(minutes=5))

    def check(at):
        require(now <= at < deadline, "monitor_authority_expired")

    approval = SimpleNamespace(account=account, check=check)
    owned = client is None
    client = client or httpx.Client(follow_redirects=False, timeout=20)

    def check_request(_):
        check(clock())

    client.event_hooks["request"].append(check_request)
    client.event_hooks["response"].append(check_request)
    report = {
        "at": now.isoformat(),
        "threads_checked": 0,
        "messages_created": 0,
        "coverage_gaps": 0,
        "requests": 0,
        "status": "complete",
    }
    remaining = [40]
    try:
        credentials = load_capability(Path(config["client_json"]), approval, client, "readonly")
        with outreach_sessions() as s:
            rows = s.scalars(
                select(Operation).where(
                    Operation.account == ledger.account_key(account), Operation.status == "accepted"
                )
            ).all()
            targets = [
                {"operation_id": r.id, **r.data}
                for r in rows
                if r.data.get("approval", {}).get("campaign_id") == manifest.campaign_id
            ]
        # Oldest checks first prevents starvation; capped independent thread work.
        targets.sort(key=lambda t: t.get("monitoring", {}).get("checked_at", ""))
        for target in targets[:10]:
            try:
                check(clock())
                with sessions() as s:
                    known = list(
                        s.scalars(
                            select(IncomingCommunication.message_id).where(
                                IncomingCommunication.account == account,
                                IncomingCommunication.classification["operation_id"].as_string()
                                == target["operation_id"],
                            )
                        )
                    )
                items = inspect_thread(
                    client, credentials.token, target, remaining=remaining, known=known
                )
                hold = target.get("monitoring", {}).get("followup_stop", False)
                delivery = target.get("delivery", "unknown")
                for resource, detached in items:
                    message, result = classify_message(resource, account, detached=detached)
                    # Persist the hold first: a classification crash cannot permit follow-up.
                    with outreach_sessions.begin() as s:
                        ledger.lock(s)
                        row = s.get(Operation, target["operation_id"])
                        if result.get("opt_out"):
                            ledger.opt_out(
                                s, account, row.data["package"]["recipient"], now=clock()
                            )
                        hold = hold or result["followup_stop"]
                        if result["delivery"] != "unknown":
                            delivery = result["delivery"]
                        row.data = {
                            **row.data,
                            "delivery": delivery,
                            "monitoring": {
                                **row.data.get("monitoring", {}),
                                "followup_stop": hold,
                                "coverage_complete": False,
                            },
                        }
                    with sessions.begin() as s:
                        report["messages_created"] += store_message(
                            s, account, target["operation_id"], message, result, clock()
                        )
                with outreach_sessions.begin() as s:
                    ledger.lock(s)
                    row = s.get(Operation, target["operation_id"])
                    row.data = {
                        **row.data,
                        "monitoring": {
                            **row.data.get("monitoring", {}),
                            "checked_at": clock().isoformat(),
                            "coverage_complete": True,
                            "followup_stop": hold,
                            "scope": "known_thread_and_exact_original_reference",
                        },
                    }
                report["threads_checked"] += 1
            except Exception:
                report["coverage_gaps"] += 1
                with outreach_sessions.begin() as s:
                    ledger.lock(s)
                    row = s.get(Operation, target["operation_id"])
                    row.data = {
                        **row.data,
                        "monitoring": {
                            **row.data.get("monitoring", {}),
                            "coverage_complete": False,
                        },
                    }
        if len(targets) > 10:
            report["coverage_gaps"] += len(targets) - 10
        report["status"] = "partial" if report["coverage_gaps"] else "complete"
    finally:
        client.event_hooks["request"].remove(check_request)
        client.event_hooks["response"].remove(check_request)
        if owned:
            client.close()
    report["requests"] = 40 - remaining[0]
    with sessions.begin() as s:
        row = state(s)
        row.data = {**row.data, "gmail_monitoring": report}
        row.version += 1
    return report
