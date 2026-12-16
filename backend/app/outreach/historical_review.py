"""Read-only historical Gmail analysis with private content and non-dispatchable previews."""

import base64
import re
from datetime import UTC, datetime
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from uuid import uuid4

from pydantic import Field
from sqlalchemy import select, text

from app.applications.domain import digest
from app.matching.schemas import StrictModel
from app.models import (
    Application,
    CommunicationBinding,
    CommunicationNotification,
    IncomingCommunication,
)
from app.outreach.domain import CommunicationError
from app.outreach.responses import INJECTION, ResponseAnalysis, temporal


class HistoricalMessage(StrictModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    thread_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    sender: str
    subject: str = Field(max_length=1000)
    body: str = Field(max_length=80000)
    date_header: str
    sent_at: str | None
    received_at: str
    label_ids: list[str]
    source_sha256: str


class SafeText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "iframe", "object"}:
            self.skip += 1
        if tag in {"p", "div", "br", "tr", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "iframe", "object"}:
            self.skip = max(0, self.skip - 1)
        if tag in {"p", "div", "tr", "li"}:
            self.parts.append("\n")

    def handle_data(self, value):
        if not self.skip:
            self.parts.append(value)


def normalize(resource):
    try:
        headers = {}
        for h in resource["payload"].get("headers", []):
            key = h["name"].casefold()
            if key in {"from", "subject", "date"}:
                if key in headers:
                    raise ValueError("ambiguous header")
                headers[key] = str(make_header(decode_header(h["value"])))
        plain, html = [], []

        def walk(part, depth=0):
            if depth > 12:
                raise ValueError("mime depth")
            if part.get("filename"):
                return  # No attachments, even text attachments.
            mime = part.get("mimeType", "")
            if mime in {"text/plain", "text/html"}:
                encoded = part.get("body", {}).get("data", "")
                if len(encoded) > 200000:
                    raise ValueError("mime size")
                raw = base64.urlsafe_b64decode(encoded + "=" * ((-len(encoded)) % 4)).decode(
                    "utf-8"
                )
                if mime == "text/plain":
                    plain.append(raw)
                else:
                    parser = SafeText()
                    parser.feed(raw)
                    html.append("".join(parser.parts))
            for child in part.get("parts", []):
                walk(child, depth + 1)

        walk(resource["payload"])
        body = "\n".join(plain or html)
        body = re.sub(r"[\t \r\f\v]+", " ", body)
        body = "\n".join(x.strip() for x in body.splitlines() if x.strip())
        sent = None
        try:
            date = parsedate_to_datetime(headers.get("date", ""))
            if date.tzinfo is not None:
                sent = date.isoformat()
        except (ValueError, TypeError):
            pass
        sender = parseaddr(headers.get("from", ""))[1].casefold()
        if not sender or "@" not in sender:
            raise ValueError("sender missing")
        received = datetime.fromtimestamp(int(resource["internalDate"]) / 1000, UTC).isoformat()
        return HistoricalMessage(
            id=resource["id"],
            thread_id=resource["threadId"],
            sender=sender,
            subject=headers.get("subject", ""),
            body=body,
            date_header=headers.get("date", ""),
            sent_at=sent,
            received_at=received,
            label_ids=resource.get("labelIds", []),
            source_sha256=digest(resource),
        )
    except Exception:
        raise CommunicationError("historical_message_normalization_failed") from None


def analyze(message: HistoricalMessage):
    combined = message.subject + "\n" + message.body
    patterns = [
        ("assessment", r"\b(?:assessment|online test)\b"),
        ("interview", r"\binterview\b"),
        (
            "application_confirmation",
            r"thank you for applying|application (?:received|confirmation)|"
            r"we.{0,8}received your application",
        ),
        ("rejection", r"not (?:moving|move) forward|application unsuccessful|not selected"),
        ("offer", r"\b(?:job offer|offer of employment)\b"),
        ("information_request", r"additional information|request for information"),
        (
            "recruiter_response",
            r"recruiter|following up on your application|discuss your application",
        ),
    ]
    category = "unrelated"
    quote = ""
    confidence = 0.0
    # Subject-first avoids mistaking generic interview resources in confirmations for invitations.
    for source in [message.subject, message.body]:
        for candidate, pattern in patterns:
            match = re.search(pattern, source, re.I)
            if match:
                category, quote, confidence = candidate, match.group(), 0.9
                break
        if quote:
            break
    company = role = None
    for pattern in [r"applying to ([^!\n]+)", r"^(.+?) Careers\b", r"\bat ([^\n]+)$"]:
        found = re.search(pattern, message.subject, re.I)
        if found:
            company = found.group(1).strip()
            break
    for pattern in [
        r"application for the (.+?)\s*\(ID:",
        r"for (.+?) at [^\n]+$",
        r"interest in the (.+?) role at",
    ]:
        found = re.search(pattern, combined, re.I)
        if found:
            role = found.group(1).strip()
            break
    req = re.search(r"\b(?:Job ID|Req(?:uisition)? ID|ID):\s*([A-Za-z0-9_-]+)", message.body, re.I)
    actions = []
    for line in message.body.splitlines():
        if re.search(
            r"check back|sign into|continue with the assessment|take it whenever|"
            r"link expires|start your interview",
            line,
            re.I,
        ):
            actions.append(line[:1000])
    dates = []
    for line in message.body.splitlines():
        if not re.search(
            r"deadline|expires|complete.{0,20}by|interview (?:time|date)|assessment due", line, re.I
        ):
            continue
        for match in re.finditer(
            r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?)?|"
            r"\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2})?",
            line,
        ):
            value = match.group()
            normalized = temporal(value)
            dates.append(
                {
                    **normalized,
                    "kind": "link_expiry" if re.search(r"link|expires", line, re.I) else "deadline",
                    "evidence": line,
                    "actionable": False,
                    "reason": "date_order_and_timezone_unconfirmed"
                    if "/" in value
                    else "historical_test_only"
                    if not normalized["needs_review"]
                    else "date_or_timezone_needs_review",
                }
            )
    result = ResponseAnalysis(
        category=category,
        confidence=confidence,
        evidence=quote,
        company=company,
        role=role,
        required_actions=actions[:8],
        dates=[d["original"] for d in dates][:8],
    )
    values = [
        v
        for v in [
            result.evidence,
            result.company,
            result.role,
            *result.required_actions,
            *result.dates,
        ]
        if v
    ]
    if any(v not in combined for v in values):
        raise CommunicationError("ungrounded_historical_analysis")
    return {
        "analysis": result.model_dump(mode="json"),
        "dates": dates,
        "requisition_id": req.group(1) if req else None,
        "historical_test_only": True,
        "actions_executed": False,
        "actionable": False,
        "method": "deterministic_subject_first_rules",
        "needs_review": True,
        "prompt_injection_suspected": bool(INJECTION.search(combined)),
        "sender_authentication": "not_independently_verified",
        "date_header_timezone_not_used_for_deadlines": True,
    }


def store_review(session, account, message, analysis, now=None):
    url = session.get_bind().url
    if (
        url.database not in {"careerpilot_test", "careerpilot_gmail_review"}
        or url.host not in {"127.0.0.1", "localhost"}
        or url.get_backend_name() != "postgresql"
    ):
        raise CommunicationError("isolated_gmail_review_database_required")
    now = now or datetime.now(UTC)
    account_key = "gmail-review:" + digest(account.casefold())
    message_key = digest({"account": account_key, "message": message.id})
    thread_key = digest({"account": account_key, "thread": message.thread_id})
    sender_key = digest(message.sender)
    original = {
        "content_sha256": digest(message.model_dump(exclude={"label_ids", "source_sha256"})),
        "thread_key": thread_key,
        "sender_key": sender_key,
        "historical_test_only": True,
    }
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": "gmail-review:" + message_key},
    )
    existing = session.scalar(
        select(IncomingCommunication).where(
            IncomingCommunication.account == account_key,
            IncomingCommunication.message_id == message_key,
        )
    )
    if existing:
        if existing.original != original:
            raise CommunicationError("historical_message_identity_conflict")
        return {
            "created": False,
            "association": existing.classification["association"],
            "category": existing.classification["category"],
        }
    binding = session.scalar(
        select(CommunicationBinding).where(
            CommunicationBinding.account == account_key,
            CommunicationBinding.thread_id == thread_key,
            CommunicationBinding.sender == sender_key,
        )
    )
    app = session.get(Application, binding.application_id) if binding else None
    association = "verified_manual_binding" if app else "unmatched_no_verified_application_record"
    # Raw messages and detailed analysis live only in restricted private files.
    # PostgreSQL holds opaque IDs, digests and safe category metadata.
    summary = {
        "category": analysis["analysis"]["category"],
        "analysis_sha256": digest(analysis),
        "association": association,
        "historical_test_only": True,
        "actionable": False,
        "needs_review": True,
        "private_artifact_key": message_key,
    }
    item = IncomingCommunication(
        id=str(uuid4()),
        account=account_key,
        message_id=message_key,
        thread_id=thread_key,
        outreach_id=None,
        application_id=app.id if app else None,
        classification=summary,
        original=original,
        received_at=now,
    )
    session.add(item)
    session.add(
        CommunicationNotification(
            id="historical-preview:" + message_key,
            payload={
                "kind": summary["category"],
                "message_key": message_key,
                "historical_test_only": True,
                "urgent": False,
                "actionable": False,
                "live_delivery_allowed": False,
                "association": association,
            },
            status="preview",
            created_at=now,
        )
    )
    session.flush()
    return {"created": True, "association": association, "category": summary["category"]}
