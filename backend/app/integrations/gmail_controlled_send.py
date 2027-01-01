"""One approved send, verified campaign PDF and exact-ID readback; no draft APIs."""

import base64
import json
import re
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
from typing import Literal

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from pydantic import Field

from app.integrations import gmail_compose_consent, gmail_readonly_oauth
from app.integrations.google_readonly import client_config, effective_scopes, secure_vault
from app.matching.schemas import StrictModel
from app.outreach.execution_domain import ID, SHA, mime, require, sha, utcnow

BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


class ReadAcceptanceApproval(StrictModel):
    action: Literal["reconcile_exact_outreach_acceptance"]
    approved: Literal[True]
    account: str
    operation_id: str = Field(pattern=ID)
    package_sha256: str = Field(pattern=SHA)
    message_id: str = Field(pattern=ID)
    starts_at: datetime
    expires_at: datetime

    def check(self, now=None):
        now = now or utcnow()
        require(
            self.starts_at.tzinfo is not None
            and self.expires_at.tzinfo is not None
            and self.starts_at <= now < self.expires_at
            and self.expires_at - self.starts_at <= timedelta(minutes=30),
            "reconciliation_approval_expired",
        )


def load_capability(path, approval, client, capability, *, clock=utcnow):
    """Reuse separate existing vault records; never consent or widen scopes."""
    approval.check(clock())
    require(capability in {"compose", "readonly"}, "invalid_gmail_capability")
    module = gmail_compose_consent if capability == "compose" else gmail_readonly_oauth
    cid = client_config(path)["installed"]["client_id"]
    key = gmail_readonly_oauth.account_key(cid, approval.account)
    vault = secure_vault()
    try:
        cred = Credentials.from_authorized_user_info(
            json.loads(vault.get_password(module.SERVICE, key))
        )
        require(
            cred.client_id == cid
            and cred.token_uri == "https://oauth2.googleapis.com/token"
            and effective_scopes(cred) == set(module.SCOPES)
            and bool(cred.refresh_token),
            "credential_binding_mismatch",
        )
        refreshed = not cred.valid
        if refreshed:
            request = Request()
            cred.refresh(lambda **kw: request(**{**kw, "timeout": 20}))
        module.validate(cred, cid)
        require(cred.valid, "credential_not_valid")
        approval.check(clock())
        gmail_readonly_oauth.verify_account(cred, approval.account, client)
        if refreshed:
            vault.set_password(module.SERVICE, key, cred.to_json())
        return cred
    except Exception:
        # No raw provider errors, stored token JSON, personal address or headers in logs.
        raise ValueError("outreach_oauth_preflight_failed") from None


def receipt_identity(receipt):
    require(isinstance(receipt, dict), "invalid_acceptance_receipt")
    require(
        all(
            isinstance(receipt.get(k), str) and re.fullmatch(ID, receipt[k])
            for k in ["id", "threadId"]
        ),
        "invalid_acceptance_identity",
    )
    return {"id": receipt["id"], "threadId": receipt["threadId"]}


def verify_sent(resource, package, operation_id, expected_id, expected_thread=None):
    try:
        identity = receipt_identity(resource)
        require(
            identity["id"] == expected_id
            and (expected_thread is None or identity["threadId"] == expected_thread),
            "sent_identity_mismatch",
        )
        labels = resource["labelIds"]
        require(
            isinstance(labels, list) and "SENT" in labels and "DRAFT" not in labels,
            "sent_label_required",
        )
        raw = base64.b64decode(
            resource["raw"] + "=" * (-len(resource["raw"]) % 4), altchars=b"-_", validate=True
        )
        require(len(raw) <= 8_000_000, "sent_resource_too_large")
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        require(not msg.defects, "sent_mime_mismatch")
        if package.attachments:
            require(msg.get_content_type() == "multipart/mixed", "sent_mime_mismatch")
            parts = list(msg.iter_parts())
            require(
                len(parts) == 2 and all(not p.defects and not p.is_multipart() for p in parts),
                "sent_attachment_parts_mismatch",
            )
            content, attached = parts
            asset = package.attachments[0]
            data = attached.get_payload(decode=True)
            require(
                attached.get_content_type() == "application/pdf"
                and attached.get_content_disposition() == "attachment"
                and attached.get_filename() == asset.filename
                and isinstance(data, bytes)
                and len(data) == asset.size_bytes
                and sha(data) == asset.sha256
                and data.startswith(b"%PDF-"),
                "sent_attachment_integrity_mismatch",
            )
        else:
            require(not msg.is_multipart(), "sent_mime_mismatch")
            content = msg
        require(
            content.get_content_type() == "text/plain"
            and not content.get_filename()
            and content.get_content_disposition() in {None, "inline"},
            "sent_mime_mismatch",
        )
        require(
            not any(
                msg.get_all(k)
                for k in ["Cc", "Bcc", "Reply-To", "Resent-To", "Resent-Cc", "Resent-Bcc"]
            ),
            "unexpected_recipient_headers",
        )
        for key, expected in {
            "From": package.account,
            "To": package.recipient,
            "Subject": package.subject,
            "X-CareerPilot-Package-SHA256": package.fingerprint(),
            "X-CareerPilot-Operation-ID": operation_id,
        }.items():
            values = msg.get_all(key, [])
            require(len(values) == 1 and str(values[0]).strip() == expected, "sent_header_mismatch")
        require(
            content.get_content().replace("\r\n", "\n") == package.body + "\n",
            "sent_body_or_attachment_mismatch",
        )
        if package.reply:
            require(identity["threadId"] == package.reply["thread_id"], "followup_thread_mismatch")
            from app.applications.domain import digest

            original = (
                f"<careerpilot-{digest(package.reply['parent_operation_id'])}@careerpilot.invalid>"
            )
            require(
                msg.get_all("In-Reply-To", []) == [original]
                and msg.get_all("References", []) == [original],
                "followup_reference_mismatch",
            )
        return {
            **identity,
            "package_sha256": package.fingerprint(),
            "raw_evidence_sha256": sha(raw),
            "acceptance_verified": True,
            **(
                {
                    "attachment_sha256": package.attachments[0].sha256,
                    "attachment_filename": package.attachments[0].filename,
                    "attachment_integrity_verified": True,
                }
                if package.attachments
                else {}
            ),
        }
    except Exception:
        raise ValueError("gmail_acceptance_readback_mismatch") from None


class ControlledGmail:
    def __init__(self, client, credential_loader, *, clock=utcnow, assets=None):
        self.client, self.loader, self.clock = client, credential_loader, clock
        self.bound = None
        self.send_requests = 0
        self.assets = dict(assets or {})

    def prepare(self, approval, package, raw):
        self.bound = None
        approval.bind(package, raw, self.clock())
        require(
            raw == mime(package, approval.operation_id, self.assets), "mime_bytes_not_canonical"
        )
        self.compose = self.loader(approval, "compose")
        self.readonly = self.loader(approval, "readonly")
        require(
            self.compose.valid
            and self.readonly.valid
            and effective_scopes(self.compose) == set(gmail_compose_consent.SCOPES)
            and effective_scopes(self.readonly) == set(gmail_readonly_oauth.SCOPES),
            "credential_scope_mismatch",
        )
        # Loader verifies account independently for each capability.
        self.bound = (approval.model_dump(mode="json"), package.fingerprint(), sha(raw))

    def _json(self, method, path, credentials, *, body=None, params=None):
        require(
            (
                method == "POST"
                and path == "/messages/send"
                and params is None
                and isinstance(body, dict)
                and (
                    set(body) == {"raw"}
                    or (set(body) == {"raw", "threadId"} and re.fullmatch(ID, body["threadId"]))
                )
            )
            or (
                method == "GET"
                and re.fullmatch(r"/messages/" + ID[1:-1], path)
                and body is None
                and params == {"format": "raw", "fields": "id,threadId,labelIds,raw"}
            ),
            "controlled_gmail_endpoint_rejected",
        )
        scopes = gmail_compose_consent.SCOPES if method == "POST" else gmail_readonly_oauth.SCOPES
        require(
            credentials.valid and effective_scopes(credentials) == set(scopes),
            "credential_scope_mismatch",
        )
        try:
            with self.client.stream(
                method,
                BASE + path,
                json=body,
                params=params,
                headers={"Authorization": "Bearer " + credentials.token},
                timeout=30,
                follow_redirects=False,
            ) as response:
                require(response.status_code == 200, "gmail_request_failed_or_uncertain")
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    require(len(data) <= 12_000_000, "gmail_response_too_large")
                return json.loads(data)
        except Exception:
            raise ValueError("gmail_request_failed_or_uncertain") from None

    def send(self, approval, package, raw):
        approval.bind(package, raw, self.clock())
        require(
            self.bound == (approval.model_dump(mode="json"), package.fingerprint(), sha(raw)),
            "transport_not_preflight_bound",
        )
        require(self.send_requests == 0, "one_http_send_attempt_only")
        require(self.compose.valid, "compose_expired_after_preflight")
        require(
            self.readonly.valid
            and effective_scopes(self.compose) == set(gmail_compose_consent.SCOPES)
            and effective_scopes(self.readonly) == set(gmail_readonly_oauth.SCOPES),
            "credential_scope_mismatch",
        )
        self.send_requests += 1  # Before HTTP, including timeouts or uncertain failures.
        result = self._json(
            "POST",
            "/messages/send",
            self.compose,
            body={
                "raw": base64.urlsafe_b64encode(raw).decode(),
                **({"threadId": package.reply["thread_id"]} if package.reply else {}),
            },
        )
        return receipt_identity(result)

    def _get(self, message_id, credentials):
        require(bool(re.fullmatch(ID, message_id)), "invalid_readback_id")
        return self._json(
            "GET",
            "/messages/" + message_id,
            credentials,
            params={"format": "raw", "fields": "id,threadId,labelIds,raw"},
        )

    def verify(self, approval, package, receipt):
        approval.check(self.clock())
        require(
            self.bound is not None
            and self.bound[0] == approval.model_dump(mode="json")
            and self.bound[1] == package.fingerprint(),
            "readback_approval_mismatch",
        )
        receipt = receipt_identity(receipt)
        return verify_sent(
            self._get(receipt["id"], self.readonly),
            package,
            approval.operation_id,
            receipt["id"],
            receipt["threadId"],
        )

    def reconcile(self, approval: ReadAcceptanceApproval, package):
        approval.check(self.clock())
        require(
            approval.account == package.account
            and approval.package_sha256 == package.fingerprint()
            and package.mode == "message",
            "reconciliation_package_mismatch",
        )
        cred = self.loader(approval, "readonly")
        require(
            cred.valid and effective_scopes(cred) == set(gmail_readonly_oauth.SCOPES),
            "readonly_credential_required",
        )
        approval.check(self.clock())
        return verify_sent(
            self._get(approval.message_id, cred),
            package,
            approval.operation_id,
            approval.message_id,
        )
