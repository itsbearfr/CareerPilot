"""Gmail REST/OAuth contract exercised ONLY through an in-memory transport.

There is deliberately no live credential loader or network transport switch.
"""

import base64
import hashlib
import json
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import Field

from app.matching.schemas import StrictModel
from app.outreach.domain import CommunicationError, DeliveryRejected, DeliveryUnknown, sandbox_email
from app.outreach.generation import MessageContent

COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
READONLY = "https://www.googleapis.com/auth/gmail.readonly"


class GmailOAuthConfig(StrictModel):
    application: Literal["CareerPilot"] = "CareerPilot"
    client_type: Literal["desktop"] = "desktop"
    scopes: tuple[str, ...] = (COMPOSE, READONLY)
    credential_store: Literal["CareerPilot.Gmail.OAuth"] = "CareerPilot.Gmail.OAuth"
    live_enabled: Literal[False] = False


class MockOAuthToken(StrictModel):
    access_token: Literal["sandbox-token"] = "sandbox-token"
    scopes: tuple[str, ...] = (COMPOSE, READONLY)
    expired: bool = False
    revoked: bool = False


class InboxMessage(StrictModel):
    id: str = Field(pattern=r"^sandbox-[a-zA-Z0-9_-]+$")
    threadId: str = Field(pattern=r"^sandbox-[a-zA-Z0-9_-]+$")
    sender: str
    subject: str = Field(max_length=200)
    body: str = Field(max_length=20000)
    date_header: str
    internalDate: str = Field(pattern=r"^[0-9]{13}$")


def gmail_resource(message: InboxMessage):
    """Synthetic fixture rendered in the Gmail format=full resource shape."""
    return {
        "id": message.id,
        "threadId": message.threadId,
        "internalDate": message.internalDate,
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": message.sender},
                {"name": "Subject", "value": message.subject},
                {"name": "Date", "value": message.date_header},
            ],
            "body": {"data": base64.urlsafe_b64encode(message.body.encode()).decode()},
        },
    }


def decode_resource(resource):
    payload = resource["payload"]
    headers = {}
    for header in payload.get("headers", []):
        key = header["name"].casefold()
        if key in {"from", "date", "subject"} and key in headers:
            raise CommunicationError("ambiguous_message_headers")
        headers[key] = header["value"]
    bodies = []

    def walk(part, depth=0):
        if depth > 10:
            raise CommunicationError("message_nesting_limit")
        if part.get("mimeType") == "text/plain" and not part.get("filename"):
            data = part.get("body", {}).get("data", "")
            if len(data) > 30000:
                raise CommunicationError("message_size_limit")
            bodies.append(base64.urlsafe_b64decode(data + "=" * ((-len(data)) % 4)).decode("utf-8"))
        for child in part.get("parts", [])[:30]:
            walk(child, depth + 1)

    walk(payload)
    if not bodies:
        raise CommunicationError("plain_text_message_review_required")
    return InboxMessage(
        id=resource["id"],
        threadId=resource["threadId"],
        sender=parseaddr(headers["from"])[1],
        subject=headers.get("subject", ""),
        body="\n".join(bodies),
        date_header=headers.get("date", ""),
        internalDate=resource["internalDate"],
    ).model_dump()


def mime_message(account, recipient, content: MessageContent, identity):
    sandbox_email(account)
    sandbox_email(recipient)
    if not content.attachment.approved or content.content_hash != content.fingerprint():
        raise CommunicationError("content_or_attachment_not_approved")
    message = EmailMessage()
    message["From"] = account
    message["To"] = recipient
    message["Subject"] = content.subject
    message["Message-ID"] = f"<{identity}@careerpilot.invalid>"
    message.set_content(content.body)
    message.add_attachment(
        content.attachment.content.encode(),
        maintype="application",
        subtype="pdf",
        filename=content.attachment.filename,
    )
    # Stable bytes across retries; Message-ID is correlation, NOT Gmail idempotency.
    message.set_boundary("careerpilot_" + content.content_hash)
    return base64.urlsafe_b64encode(message.as_bytes()).decode()


class MockGmailTransport(httpx.MockTransport):
    def __init__(self):
        self.namespace = uuid4().hex[:12]
        self.account = "candidate@careerpilot.invalid"
        self.drafts = {}
        self.sent = {}
        self.inbox = {}
        self.calls = []
        self.failure = None
        super().__init__(self.handle)

    def handle(self, request):
        self.calls.append((request.method, request.url.path))
        if request.headers.get("authorization") != "Bearer sandbox-token":
            return httpx.Response(401)
        path = request.url.path.removeprefix("/gmail/v1/users/me")
        body = json.loads(request.content) if request.content else {}
        if path == "/profile":
            return httpx.Response(200, json={"emailAddress": self.account})
        if path == "/drafts" and request.method == "POST":
            key = (
                "sandbox-draft-" + self.namespace + "-" + str(len(self.drafts) + len(self.sent) + 1)
            )
            self.drafts[key] = body["message"]["raw"]
            if self.failure == "draft_timeout":
                raise httpx.ReadTimeout("synthetic timeout")
            return httpx.Response(200, json={"id": key})
        if path == "/drafts/send":
            if self.failure == "reject":
                return httpx.Response(400)
            if self.failure == "before_send":
                raise httpx.ReadTimeout("synthetic timeout")
            raw = self.drafts.pop(body["id"], None)
            if raw is None:
                return httpx.Response(404)
            key = "sandbox-sent-" + self.namespace + "-" + str(len(self.sent) + 1)
            receipt = {
                "id": key,
                "threadId": "sandbox-thread-" + self.namespace + "-" + str(len(self.sent) + 1),
            }
            self.sent[key] = {**receipt, "raw": raw}
            if self.failure == "after_send":
                raise httpx.ReadTimeout("synthetic lost acknowledgment")
            return httpx.Response(200, json=receipt)
        if path.startswith("/drafts/"):
            raw = self.drafts.get(path.split("/")[-1])
            return (
                httpx.Response(200, json={"message": {"raw": raw}}) if raw else httpx.Response(404)
            )
        if path == "/messages":
            collection = self.sent if request.url.params.get("labelIds") == "SENT" else self.inbox
            return httpx.Response(200, json={"messages": [{"id": key} for key in collection]})
        if path.startswith("/messages/"):
            key = path.split("/")[-1]
            value = self.inbox.get(key) or self.sent.get(key)
            return httpx.Response(200, json=value) if value else httpx.Response(404)
        return httpx.Response(400)


class GmailAdapter:
    def __init__(
        self, transport: MockGmailTransport, token=None, account="candidate@careerpilot.invalid"
    ):
        if type(transport) is not MockGmailTransport:
            raise CommunicationError("mock_gmail_transport_required")
        self.transport = transport
        self.token = token or MockOAuthToken()
        self.account = sandbox_email(account)
        self.client = httpx.Client(
            transport=transport,
            base_url="https://gmail.googleapis.com",
            timeout=10,
            follow_redirects=False,
            trust_env=False,
        )

    def close(self):
        self.client.close()

    def request(self, method, path, scope, **kwargs):
        if self.token.expired or self.token.revoked or scope not in self.token.scopes:
            raise CommunicationError("oauth_consent_or_refresh_required")
        try:
            response = self.client.request(
                method,
                "/gmail/v1/users/me" + path,
                headers={"Authorization": "Bearer " + self.token.access_token},
                **kwargs,
            )
        except httpx.HTTPError:
            raise DeliveryUnknown("gmail_outcome_unknown") from None
        if response.status_code in {401, 403}:
            raise CommunicationError("oauth_consent_or_refresh_required")
        if response.status_code >= 500 or response.status_code == 429:
            raise DeliveryUnknown("gmail_outcome_unknown")
        if not response.is_success:
            raise DeliveryRejected("gmail_request_rejected")
        return response.json()

    def verify_account(self, scope):
        # Scope checked before even the mock account read.
        profile = self.request("GET", "/profile", scope)
        if profile.get("emailAddress") != self.account:
            raise CommunicationError("designated_account_mismatch")

    def create_draft(self, raw):
        self.verify_account(COMPOSE)
        return self.request("POST", "/drafts", COMPOSE, json={"message": {"raw": raw}})

    def send_draft(self, draft_id, expected_raw):
        self.verify_account(COMPOSE)
        draft = self.request("GET", "/drafts/" + draft_id, COMPOSE, params={"format": "raw"})
        if draft.get("message", {}).get("raw") != expected_raw:
            raise DeliveryRejected("provider_draft_changed")
        return self.request("POST", "/drafts/send", COMPOSE, json={"id": draft_id})

    def messages(self, sent=False):
        self.verify_account(READONLY)
        result = []
        page = None
        for _ in range(5):
            params = {"maxResults": 100, "labelIds": "SENT" if sent else "INBOX"}
            if page:
                params["pageToken"] = page
            listing = self.request("GET", "/messages", READONLY, params=params)
            for entry in listing.get("messages", [])[:100]:
                resource = self.request(
                    "GET",
                    "/messages/" + entry["id"],
                    READONLY,
                    params={"format": "raw" if sent else "full"},
                )
                result.append(resource if sent else decode_resource(resource))
            page = listing.get("nextPageToken")
            if not page:
                return result
        raise CommunicationError("mailbox_page_limit_manual_review")

    def reconcile(self, raw):
        matches = [m for m in self.messages(sent=True) if m.get("raw") == raw]
        if len(matches) != 1:
            raise CommunicationError("delivery_still_uncertain")
        return {k: matches[0][k] for k in ("id", "threadId")}


def raw_hash(raw):
    return hashlib.sha256(raw.encode()).hexdigest()
