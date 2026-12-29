"""Bounded history adapter for the isolated outreach rehearsal. No network or callback."""

import base64
import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.applications.domain import ApplicationError, digest
from app.campaigns.authorization import require
from app.campaigns.followups import POLICY, schedule
from app.campaigns.monitoring import classify_message, store_message
from app.models import IncomingCommunication
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_models import Operation
from app.outreach.responses import temporal
from app.repositories.planning import state
from app.workbench import review
from app.workbench.common import Revision
from app.workbench.simulation import runtime


def reference(op):
    return "<careerpilot-" + digest(op) + "@careerpilot.invalid>"


def fixture_message(parent, body, *, detached=False, number=1):
    package = parent.data["package"]
    receipt = parent.data["receipt"]
    sent = datetime.fromisoformat(parent.data["began_at"])
    sender = "mailer-daemon@study.invalid" if detached else package["recipient"]
    headers = {
        "From": sender,
        "To": package["account"],
        "Subject": "Re: Enquiry",
        "In-Reply-To": reference(parent.id),
    }
    return dict(
        operation=parent.id,
        account=package["account"],
        original=receipt["id"],
        resource=dict(
            id="in-" + digest([parent.id, number])[:24],
            threadId="detached" if detached else receipt["threadId"],
            internalDate=str(int(sent.timestamp() * 1000) + number),
            labelIds=["INBOX"],
            payload=dict(
                mimeType="text/plain",
                headers=[dict(name=k, value=v) for k, v in headers.items()],
                body=dict(data=base64.urlsafe_b64encode(body.encode()).decode()),
            ),
        ),
    )


def associate(parent, event):
    data = parent.data
    package = data["package"]
    receipt = data["receipt"]
    account = package["account"]
    require(
        parent.status == "accepted"
        and receipt["acceptance_verified"] is True
        and event["account"] == account
        and event["operation"] == parent.id
        and event["original"] == receipt["id"],
        "unbound_history",
    )
    raw = event["resource"]
    require(raw["id"] != receipt["id"] and len(json.dumps(raw)) <= 262144, "invalid_event")
    detached = raw["threadId"] != receipt["threadId"]
    msg, result = classify_message(raw, account, detached=detached)
    headers = raw["payload"]["headers"]

    def values(name):
        return [h["value"] for h in headers if h["name"].casefold() == name]

    require(
        values("to") == [account]
        and values("in-reply-to") == [reference(parent.id)]
        and datetime.fromisoformat(msg.received_at) >= datetime.fromisoformat(data["began_at"]),
        "message_reference_required",
    )
    if detached:
        require(
            msg.sender == "mailer-daemon@study.invalid"
            and result["delivery"] in {"delayed", "bounced"},
            "unrelated_delivery_notice",
        )
    else:
        require(
            msg.sender == package["recipient"].casefold()
            and values("from") == [package["recipient"]],
            "sender_mismatch",
        )

    text = msg.subject + "\n" + msg.body
    kind = result["category"]
    auto = bool(
        re.search(r"out of (?:the )?office|automatic reply|auto[- ]?reply", text, re.I)
        or values("auto-submitted")
        and values("auto-submitted") != ["no"]
    )
    ambiguous = bool(
        re.search(
            r"ignore .*instructions|^>|on .* wrote:|https?://|forwarded message", text, re.I | re.M
        )
        or raw["payload"].get("mimeType") != "text/plain"
        or (
            re.search(r"offer|interview|interested", text, re.I)
            and re.search(r"not selected|not moving forward|unsuccessful", text, re.I)
        )
    )
    if result.get("opt_out") or re.search(r"stop contacting|opt[- ]out|don't contact", text, re.I):
        kind = "opt_out"
        result["opt_out"] = True
    elif result["delivery"] != "unknown":
        pass
    elif auto:
        kind = "auto"
    elif ambiguous:
        kind = "manual_review"
    elif kind == "related_message_requires_review":
        kind = "interest" if re.search(r"\binterested in your\b", text, re.I) else "manual_review"
    human = kind in {
        "interest",
        "recruiter_response",
        "interview",
        "assessment",
        "information_request",
        "offer",
        "rejection",
    }
    date = re.search(
        r"\b(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) at "
        r"\d{1,2}(?::\d\d)?(?: ?[ap]m)?(?: [A-Z]{2,4})?|"
        r"\d{4}-\d\d-\d\d(?:T[\d:]+(?:Z|[+-]\d\d:\d\d))?)\b",
        msg.body,
    )
    when = temporal(date.group()) if date else None
    question = (
        "Could you confirm the date, time and time zone?"
        if when and when["needs_review"]
        else (
            "Could you clarify the next step?"
            if kind != "information_request"
            else "Which details would be most helpful?"
        )
    )
    suggest = human and kind != "rejection" and not ambiguous
    return msg, {
        **result,
        "category": kind,
        "followup_stop": True,
        "human": human and not auto,
        "date": when,
        "suggestion": "Thank you for your message. " + question if suggest else None,
        "reminder": "Review the original request and confirm timing." if suggest else None,
    }


def summary(m, now):
    at = m.get("checked_at")
    events = m.get("events", [])
    if not m.get("coverage_complete"):
        coverage = m.get("coverage", "unavailable")
    elif not at or not timedelta(0) <= now - datetime.fromisoformat(at) <= timedelta(minutes=5):
        coverage = "stale"
    else:
        coverage = "current" if events else "confirmed zero"
    stop = bool(m.get("followup_stop"))
    return dict(
        coverage=coverage,
        checked=at,
        events=events,
        decision="Follow-up stopped"
        if stop
        else "Hold for review"
        if coverage != "confirmed zero"
        else "Proposal only · No scheduled send",
        recovery="Check the known thread again."
        if coverage in {"stale", "partial", "unavailable"}
        else None,
        watch=m.get("renewal", "disabled"),
        watchExpiry=m.get("watch_expiry"),
    )


def notification(payload, subscription, account):
    """Caller must authenticate its private subscription. This returns a hint only."""
    require(subscription and payload.get("subscription") == subscription, "untrusted_subscription")
    try:
        encoded = payload["message"]["data"]
        require(isinstance(encoded, str) and len(encoded) < 2048, "oversized_notification")
        hint = json.loads(base64.b64decode(encoded, validate=True))
        require(
            hint["emailAddress"] == account and re.fullmatch(r"\d{1,20}", hint["historyId"]),
            "wrong_watch_account",
        )
        return int(hint["historyId"])
    except (KeyError, ValueError, TypeError, AttributeError):
        raise ApplicationError("bad_watch_trigger") from None


@dataclass
class History:
    """Synthetic transport. Explicit page boundaries avoid assuming consecutive provider IDs."""

    account: str
    owner: str
    subscription: str | None = None
    pages: dict = field(default_factory=dict)
    readable: bool = True
    expired: bool = False
    renewal_failure: bool = False
    # Only explicitly supplied, complete snapshots for this known operation can
    # bridge lost history. A notification alone is never proof of coverage.
    snapshots: dict = field(default_factory=dict)
    acknowledged: list = field(default_factory=list)
    after_commit: object = None

    def page(self, op, cursor):
        if not self.readable:
            return None
        if self.expired:
            snapshot = self.snapshots.get(op)
            if not isinstance(snapshot, dict) or snapshot.get("complete") is not True:
                return None
            end = snapshot.get("cursor")
            events = snapshot.get("events")
            if (
                type(end) is not int
                or not cursor < end < 10**20
                or not isinstance(events, list)
                or len(events) > 10
            ):
                return None
            return cursor, end, events, False
        pages = self.pages.get(op, [])
        if not pages and not cursor:
            return (0, 0, [], False)
        for start, end, events, more in pages:
            if start == cursor:
                return start, end, events, more
        if pages and cursor == pages[-1][1] and not pages[-1][3]:
            return cursor, cursor, [], False
        return None


def effect(s, parent, event, m, now, *, binding=None):
    msg, result = associate(parent, event)
    account = event["account"]
    created = store_message(s, account, parent.id, msg, result, now, source="disposable_recording")
    if not created:
        existing = s.scalar(
            select(IncomingCommunication).where(
                IncomingCommunication.account == account, IncomingCommunication.message_id == msg.id
            )
        )
        require(existing.classification["operation_id"] == parent.id, "conflicting_parent")
        return
    if binding:
        from app.workbench.agenda import from_mail

        from_mail(*binding, parent, msg, result)
    if result.get("opt_out"):
        ledger.opt_out(s, account, parent.data["package"]["recipient"], now)
    if result["delivery"] != "unknown":
        if parent.data["delivery"] in {"unknown", "delayed"}:
            ledger.delivery(s, parent.id, result["delivery"], msg.source_sha256, now)
        elif result["delivery"] != parent.data["delivery"]:
            result["category"] = "manual_review"
    m["followup_stop"] = True
    facts = {k: result[k] for k in ("category", "human", "date", "suggestion", "reminder")}
    m["events"] = [*m.get("events", []), dict(id=msg.id, at=msg.received_at, **facts)][-50:]


def record(row, item, parent, m, now):
    parent.data = {**parent.data, "monitoring": m}
    from app.workbench.handoff import status, store

    status(item, parent)
    item["timeline"] = summary(m, now)
    item["timeline"]["proposals"] = schedule(
        parent.data, datetime.fromisoformat(parent.data["began_at"]) + timedelta(days=14), POLICY
    )
    store(row, item)


def consume(sessions, demo, key, *, trigger=None):
    """Only a private, verified disposable caller may supply this transport."""
    history = demo.history
    require(
        type(history) is History and (history.owner, history.account) == (demo.owner, demo.sender),
        "wrong_history_scope",
    )
    target = notification(trigger, history.subscription, demo.sender) if trigger else None
    for _ in range(4):
        with sessions.begin() as s:
            demo.verify(s, demo.owner)
            row = state(s)
            item = deepcopy(review.reviews(row.data.get("workbench", {})).get(key))
            require(
                item and item["owner"] == demo.owner and item.get("operationId"), "review_missing"
            )
            ledger.lock(s)
            op = item["operationId"]
            parent = s.get(Operation, op)
            require(
                parent
                and parent.status == "accepted"
                and parent.account == ledger.account_key(demo.sender)
                and parent.data["package"]["source_review_hash"]
                and parent.data["approval"]["package_sha256"] == item["packageHash"],
                "unknown_operation",
            )
            m = deepcopy(parent.data.get("monitoring", {}))
            now = demo.now
            cursor = m.get("cursor", 0)
            if not history.subscription:
                m["renewal"] = "disabled"
            if history.subscription:
                if history.renewal_failure:
                    m["renewal"] = "failed · use polling"
                else:
                    try:
                        renew = datetime.fromisoformat(m.get("watch_expiry")) <= now + timedelta(
                            hours=1
                        )
                    except (TypeError, ValueError):
                        renew = True
                    if renew or m.get("renewal") != "active":
                        m.update(
                            watch_expiry=(now + timedelta(days=1)).isoformat(), renewal="active"
                        )
            if target is not None:
                m["target"] = max(target, m.get("target", 0))
            page = history.page(op, cursor)
            m.update(
                coverage_complete=False, coverage="partial" if history.readable else "unavailable"
            )
            more = False
            ack = False
            if page is not None:
                start, end, events, more = page
                try:
                    require(
                        start == cursor
                        and end >= start
                        and (end > start or not events and not more)
                        and len(events) <= 10,
                        "history_gap",
                    )
                    for event in events:
                        effect(s, parent, event, m, now, binding=(row, item))
                except (ApplicationError, CommunicationError, KeyError, TypeError, ValueError):
                    more = False
                    m["followup_stop"] = True
                else:
                    ack = True
                    m.update(cursor=end)
                    if not more and end >= m.get("target", 0):
                        m.update(coverage_complete=True, checked_at=now.isoformat())
            record(row, item, parent, m, now)
        if ack:
            if history.after_commit:
                history.after_commit()
            history.acknowledged.append((op, m["cursor"]))
        if not more:
            break
    return item["timeline"]


class Check(Revision):
    key: str = Field(pattern=r"^review-[a-zA-Z0-9_-]{16,80}$")
    action: Literal["poll", "reply"]


def install(router, app):
    @router.post("/outreach/monitor")
    def monitor(req: Check):
        if not review.enabled():
            raise HTTPException(404)
        sessions = app.state.sessions
        with sessions.begin() as s:
            demo = runtime(app, s)
            review.require(demo and type(demo.history) is History, "simulation_required")
            row = state(s)
            item = review.reviews(row.data.get("workbench", {})).get(req.key)
            review.require(
                row.version == req.version
                and item
                and item["owner"] == demo.owner
                and item.get("operationId")
            )
            parent = s.get(Operation, item["operationId"])
            review.require(parent and parent.status == "accepted")
            if req.action == "reply":
                message = fixture_message(
                    parent, "Could you share additional information by Friday at 3?"
                )
                demo.history.pages.setdefault(parent.id, [(0, 1, [message], False)])
        try:
            return consume(sessions, demo, req.key)
        except (ApplicationError, CommunicationError):
            raise HTTPException(409, "monitoring_unavailable") from None
