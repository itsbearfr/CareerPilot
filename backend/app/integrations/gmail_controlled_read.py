"""Exact-message GET adapter. No listing, attachment downloads, labels or write endpoints."""

import json
from datetime import UTC, datetime
from typing import Literal

from pydantic import Field, model_validator

from app.integrations.gmail_readonly_oauth import SCOPES, ConsentApproval, verify_account
from app.integrations.google_readonly import GoogleReadError, effective_scopes
from app.matching.schemas import StrictModel


class MessageTarget(StrictModel):
    message_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    expected_thread_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,128}$")


class MessageReadApproval(StrictModel):
    operation: Literal["read_exact_gmail_test_messages"]
    approved: Literal[True]
    expected_account: str
    targets: list[MessageTarget] = Field(min_length=1, max_length=4)
    valid_from: datetime
    expires_at: datetime

    @model_validator(mode="after")
    def unique_targets(self):
        if len({t.message_id for t in self.targets}) != len(self.targets):
            raise ValueError("duplicate_message_target")
        # Same strict account/time validation as the separate consent gate.
        self.expected_account = ConsentApproval.email(self.expected_account)
        return self

    def check(self, now=None):
        now = now or datetime.now(UTC)
        if (
            self.valid_from.tzinfo is None
            or self.expires_at.tzinfo is None
            or not self.valid_from <= now < self.expires_at
        ):
            raise GoogleReadError("gmail_message_approval_expired_or_invalid")


def fetch_approved_messages(client, credentials, approval: MessageReadApproval):
    approval.check()
    if effective_scopes(credentials) != set(SCOPES):
        raise GoogleReadError("gmail_readonly_scope_required")
    verify_account(credentials, approval.expected_account, client)
    results = []
    for target in approval.targets:
        approval.check()
        if effective_scopes(credentials) != set(SCOPES):
            raise GoogleReadError("gmail_readonly_scope_required")
        url = "https://gmail.googleapis.com/gmail/v1/users/me/messages/" + target.message_id
        try:
            with client.stream(
                "GET",
                url,
                params={
                    "format": "full",
                    "fields": "id,threadId,labelIds,internalDate,payload,sizeEstimate",
                },
                headers={"Authorization": "Bearer " + credentials.token},
                timeout=20,
                follow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise GoogleReadError("approved_gmail_message_read_failed")
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 2_000_000:
                        raise GoogleReadError("approved_gmail_message_too_large")
                message = json.loads(body)
            if (
                message.get("id") != target.message_id
                or not isinstance(message.get("threadId"), str)
                or not message["threadId"]
                or target.expected_thread_id is not None
                and message["threadId"] != target.expected_thread_id
            ):
                raise GoogleReadError("approved_gmail_message_identity_mismatch")
            approval.check()
            if effective_scopes(credentials) != set(SCOPES):
                raise GoogleReadError("gmail_readonly_scope_required")
            results.append(message)
        except GoogleReadError:
            raise
        except Exception:
            raise GoogleReadError("approved_gmail_message_read_failed") from None
    return results
