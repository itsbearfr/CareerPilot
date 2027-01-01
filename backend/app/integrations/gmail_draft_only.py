"""Bounded compose-only adapter. No send, update, delete, attachment or inbox endpoint."""

import base64
import hashlib
import json
import re
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.integrations.gmail_compose_consent import SCOPES, SERVICE, validate
from app.integrations.gmail_readonly_oauth import account_key, verify_account
from app.integrations.google_readonly import (
    GoogleReadError,
    client_config,
    effective_scopes,
    secure_vault,
)
from app.outreach.domain import CommunicationError
from app.outreach.draft_preparation import package_hash, verify_attachment_bytes

BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
ID = r"[A-Za-z0-9_-]{1,200}"


def load_credentials(path, approval, client):
    approval.check()
    cid = client_config(path)["installed"]["client_id"]
    vault = secure_vault()
    key = account_key(cid, approval.account)
    stored = vault.get_password(SERVICE, key)
    try:
        cred = Credentials.from_authorized_user_info(json.loads(stored))
    except Exception:
        raise GoogleReadError("compose_consent_required") from None
    if (
        cred.client_id != cid
        or cred.token_uri != "https://oauth2.googleapis.com/token"
        or effective_scopes(cred) != set(SCOPES)
        or not cred.refresh_token
    ):
        raise GoogleReadError("unexpected_compose_consent_credential")
    refreshed = False
    if not cred.valid:
        try:
            request = Request()
            cred.refresh(lambda **kw: request(**{**kw, "timeout": 20}))
        except Exception:
            raise GoogleReadError("compose_refresh_failed_reconsent_required") from None
        refreshed = True
    validate(cred, cid)
    approval.check()
    verify_account(cred, approval.account, client)
    if refreshed:
        vault.set_password(SERVICE, key, cred.to_json())
    return cred, refreshed


def mime_bytes(proposal, attachment, marker):
    verify_attachment_bytes(proposal, attachment)
    if not re.fullmatch(r"<careerpilot-[a-f0-9]{64}@careerpilot\.invalid>", marker):
        raise CommunicationError("invalid_draft_marker")
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = proposal.sender
    message["To"] = proposal.recipient
    message["Subject"] = proposal.subject
    message["Message-ID"] = marker
    message["X-CareerPilot-Package-SHA256"] = package_hash(proposal)
    message.set_content(proposal.body, charset="utf-8", cte="base64")
    message.add_attachment(
        attachment, maintype="application", subtype="pdf", filename=proposal.attachment.filename
    )
    message.set_boundary("careerpilot-" + package_hash(proposal))
    return message.as_bytes()


def verify_resource(resource, proposal, marker, draft_id=None, message_id=None):
    try:
        actual_draft = resource["id"]
        gmail_message = resource["message"]
        actual_message = gmail_message["id"]
        if (
            not re.fullmatch(ID, actual_draft)
            or not re.fullmatch(ID, actual_message)
            or draft_id is not None
            and draft_id != actual_draft
            or message_id is not None
            and message_id != actual_message
            or set(gmail_message["labelIds"]) != {"DRAFT"}
        ):
            raise ValueError()
        raw = base64.urlsafe_b64decode(
            gmail_message["raw"] + "=" * (-len(gmail_message["raw"]) % 4)
        )
        parsed = BytesParser(policy=policy.default).parsebytes(raw)
        if parsed.defects or any(
            parsed.get_all(k)
            for k in ["Cc", "Bcc", "Resent-To", "Resent-Cc", "Resent-Bcc", "Reply-To"]
        ):
            raise ValueError()
        for key, expected in {
            "From": proposal.sender,
            "To": proposal.recipient,
            "Subject": proposal.subject,
            "X-CareerPilot-Package-SHA256": package_hash(proposal),
        }.items():
            values = parsed.get_all(key, [])
            value = str(values[0]) if len(values) == 1 else None
            if key == "X-CareerPilot-Package-SHA256" and value is not None:
                value = value.strip()  # RFC header folding is not part of the digest.
            if value != expected:
                raise ValueError()
        message_ids = parsed.get_all("Message-ID", [])
        rfc_message_id = str(message_ids[0]) if len(message_ids) == 1 else ""
        if not re.fullmatch(r"<[^<>\s@]+@[^<>\s@]+>", rfc_message_id):
            raise ValueError()
        # Gmail may replace the client MIME ID on draft creation. Only a GET
        # bound to BOTH persisted Gmail IDs may accept that transport change.
        marker_exact = rfc_message_id == marker
        if not marker_exact and (draft_id is None or message_id is None):
            raise ValueError()
        parts = list(parsed.iter_parts())
        if parsed.get_content_type() != "multipart/mixed" or len(parts) != 2:
            raise ValueError()
        body, pdf = parts
        if (
            body.get_content_type() != "text/plain"
            or body.get_filename()
            or body.defects
            or pdf.defects
        ):
            raise ValueError()
        if body.get_content().replace("\r\n", "\n") != proposal.body + "\n":
            raise ValueError()
        content = pdf.get_payload(decode=True)
        if (
            pdf.get_content_type() != "application/pdf"
            or pdf.get_filename() != proposal.attachment.filename
        ):
            raise ValueError()
        verify_attachment_bytes(proposal, content)
        return {
            "draft_id": actual_draft,
            "message_id": actual_message,
            "package_hash": package_hash(proposal),
            "attachment_sha256": hashlib.sha256(content).hexdigest(),
            "recipient_subject_body_exact": True,
            "attachment_filename_exact": True,
            "label_draft_only": True,
            "marker_exact": marker_exact,
            "rfc_message_id_sha256": hashlib.sha256(rfc_message_id.encode()).hexdigest(),
        }
    except Exception:
        raise CommunicationError("draft_readback_mismatch") from None


class DraftOnlyGmail:
    def __init__(self, client, credentials):
        if effective_scopes(credentials) != set(SCOPES) or not credentials.valid:
            raise GoogleReadError("valid_exact_compose_scope_required")
        self.client = client
        self.credentials = credentials
        self.create_requests = 0

    def _request(self, method, path, *, params=None, body=None):
        allowed = (
            method == "POST"
            and path == "/drafts"
            and params is None
            or method == "GET"
            and re.fullmatch(r"/drafts/" + ID, path)
            and params == {"format": "raw", "fields": "id,message(id,threadId,labelIds,raw)"}
            or method == "GET"
            and path == "/drafts"
            and isinstance(params, dict)
            and set(params) == {"q", "maxResults", "fields"}
            and re.fullmatch(
                r"rfc822msgid:careerpilot-[a-f0-9]{64}@careerpilot\.invalid", params["q"]
            )
            and params["maxResults"] == 2
            and params["fields"] == "drafts(id,message(id)),nextPageToken"
        )
        if not allowed or method == "GET" and body is not None:
            raise CommunicationError("draft_only_endpoint_rejected")
        if not self.credentials.valid or effective_scopes(self.credentials) != set(SCOPES):
            raise GoogleReadError("valid_exact_compose_scope_required")
        if method == "POST":
            if self.create_requests:
                raise CommunicationError("one_create_request_per_operation")
            self.create_requests += 1  # Count before HTTP; never auto-retry even a timeout.
        try:
            with self.client.stream(
                method,
                BASE + path,
                params=params,
                json=body,
                headers={"Authorization": "Bearer " + self.credentials.token},
                timeout=30,
                follow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise CommunicationError("draft_request_failed_or_uncertain")
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > 8_000_000:
                        raise CommunicationError("draft_response_too_large")
                return json.loads(data)
        except CommunicationError:
            raise
        except Exception:
            raise CommunicationError("draft_request_failed_or_uncertain") from None

    def create(self, raw):
        return self._request(
            "POST", "/drafts", body={"message": {"raw": base64.urlsafe_b64encode(raw).decode()}}
        )

    def get(self, draft_id):
        if not re.fullmatch(ID, draft_id):
            raise CommunicationError("invalid_draft_id")
        return self._request(
            "GET",
            "/drafts/" + draft_id,
            params={"format": "raw", "fields": "id,message(id,threadId,labelIds,raw)"},
        )

    def find_exact_marker(self, marker):
        return self._request(
            "GET",
            "/drafts",
            params={
                "q": "rfc822msgid:" + marker.strip("<>"),
                "maxResults": 2,
                "fields": "drafts(id,message(id)),nextPageToken",
            },
        )
