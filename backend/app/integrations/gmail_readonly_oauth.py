"""Separately approved Gmail OAuth and account verification; no message/write methods."""

import json
import re
from datetime import UTC, datetime
from typing import Literal

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from pydantic import field_validator

from app.integrations.google_readonly import (
    BoundedInstalledAppFlow,
    GoogleReadError,
    client_config,
    effective_scopes,
    secure_vault,
)
from app.matching.schemas import StrictModel

SCOPES = ("https://www.googleapis.com/auth/gmail.readonly",)
SERVICE = "CareerPilot.Phase4_5.GmailReadOnly.v1"
PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"


class ConsentApproval(StrictModel):
    operation: Literal["gmail_readonly_consent_and_account_check"]
    scope_and_browser_approved: Literal[True]
    profile_check_approved: Literal[True]
    expected_account: str
    valid_from: datetime
    expires_at: datetime

    @field_validator("expected_account")
    @classmethod
    def email(cls, value):
        if not re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", value
        ):
            raise ValueError("valid_designated_account_required")
        return value.casefold()

    def check(self, now=None):
        now = now or datetime.now(UTC)
        if (
            self.valid_from.tzinfo is None
            or self.expires_at.tzinfo is None
            or not self.valid_from <= now < self.expires_at
        ):
            raise GoogleReadError("gmail_consent_approval_expired_or_invalid")


def validate(credentials, client_id):
    if (
        credentials.client_id != client_id
        or credentials.token_uri != "https://oauth2.googleapis.com/token"
        or effective_scopes(credentials) != set(SCOPES)
    ):
        raise GoogleReadError("unexpected_gmail_readonly_credential")


def account_key(client_id, expected_account):
    # Separate account binding as well as capability namespace; no old token lookup.
    return client_id + ":" + expected_account.casefold()


def verify_account(credentials, expected_account, client):
    try:
        with client.stream(
            "GET",
            PROFILE_URL,
            params={"fields": "emailAddress"},
            headers={"Authorization": "Bearer " + credentials.token},
            timeout=20,
            follow_redirects=False,
        ) as response:
            if response.status_code != 200:
                raise GoogleReadError("gmail_profile_check_failed")
            data = bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > 32768:
                    raise GoogleReadError("gmail_profile_response_too_large")
            actual = json.loads(data).get("emailAddress")
        if not isinstance(actual, str) or actual.casefold() != expected_account.casefold():
            raise GoogleReadError("gmail_designated_account_mismatch")
    except GoogleReadError:
        raise
    except Exception:
        raise GoogleReadError("gmail_profile_check_failed") from None


def authorize(path, approval: ConsentApproval, client):
    approval.check()  # Before reading credentials, accessing a vault or opening a browser.
    config = client_config(path)
    vault = secure_vault()
    flow = BoundedInstalledAppFlow.from_client_config(
        config, scopes=SCOPES, autogenerate_code_verifier=True
    )
    credentials = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        open_browser=True,
        timeout_seconds=300,
        authorization_prompt_message="Complete CareerPilot Gmail read-only consent in the browser.",
        success_message=(
            "CareerPilot Gmail consent received. Return to Codex for account verification."
        ),
        prompt="consent",
        access_type="offline",
        include_granted_scopes="false",
    )
    validate(credentials, config["installed"]["client_id"])
    approval.check()
    verify_account(credentials, approval.expected_account, client)
    approval.check()
    validate(credentials, config["installed"]["client_id"])
    vault.set_password(
        SERVICE,
        account_key(credentials.client_id, approval.expected_account),
        credentials.to_json(),
    )


def load_and_verify(path, expected_account, client, *, force_refresh=False):
    # This function must only be called within a separately approved data operation.
    config = client_config(path)
    cid = config["installed"]["client_id"]
    vault = secure_vault()
    stored = vault.get_password(SERVICE, account_key(cid, expected_account))
    if not stored:
        raise GoogleReadError("gmail_consent_required")
    try:
        credentials = Credentials.from_authorized_user_info(json.loads(stored))
    except Exception:
        raise GoogleReadError("invalid_gmail_vault_record") from None
    validate(credentials, cid)
    refreshed = False
    if force_refresh or not credentials.valid:
        if not credentials.refresh_token:
            raise GoogleReadError("gmail_reconsent_required")
        try:
            request = Request()
            credentials.refresh(lambda **kwargs: request(**{**kwargs, "timeout": 20}))
        except Exception:
            raise GoogleReadError("gmail_refresh_failed_reconsent_required") from None
        validate(credentials, cid)
        if not credentials.valid:
            raise GoogleReadError("gmail_refreshed_token_invalid")
        refreshed = True
    verify_account(credentials, expected_account, client)
    if refreshed:
        vault.set_password(SERVICE, account_key(cid, expected_account), credentials.to_json())
    return credentials, refreshed
