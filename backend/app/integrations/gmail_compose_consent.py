"""Separately authorized compose consent/profile verification only; no Gmail writes."""

import json
from typing import Literal

from google.oauth2.credentials import Credentials

from app.integrations.gmail_readonly_oauth import ConsentApproval, account_key, verify_account
from app.integrations.google_readonly import (
    BoundedInstalledAppFlow,
    GoogleReadError,
    client_config,
    effective_scopes,
    secure_vault,
)

SCOPES = ("https://www.googleapis.com/auth/gmail.compose",)
SERVICE = "CareerPilot.Phase4_5.GmailDraftOnly.v1"


class ComposeConsentApproval(ConsentApproval):
    operation: Literal["gmail_compose_consent_and_account_check"]
    draft_creation_authorized: Literal[False] = False
    sending_authorized: Literal[False] = False


def validate(credentials, client_id):
    if (
        credentials.client_id != client_id
        or credentials.token_uri != "https://oauth2.googleapis.com/token"
        or effective_scopes(credentials) != set(SCOPES)
        or not credentials.valid
        or not credentials.refresh_token
    ):
        raise GoogleReadError("unexpected_compose_consent_credential")


def authorize(path, approval: ComposeConsentApproval, client):
    approval.check()  # No client/vault/browser access before the bounded approval gate.
    config = client_config(path)
    cid = config["installed"]["client_id"]
    vault = secure_vault()
    flow = BoundedInstalledAppFlow.from_client_config(
        config, scopes=SCOPES, autogenerate_code_verifier=True
    )
    credentials = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        open_browser=True,
        timeout_seconds=300,
        authorization_prompt_message="Complete CareerPilot compose consent in the browser.",
        success_message=(
            "CareerPilot compose consent received. Return to Codex for account verification. "
            "No draft or email has been created."
        ),
        prompt="consent",
        access_type="offline",
        include_granted_scopes="false",
    )
    validate(credentials, cid)
    approval.check()
    verify_account(credentials, approval.expected_account, client)
    approval.check()
    validate(credentials, cid)
    key = account_key(cid, approval.expected_account)
    serialized = credentials.to_json()
    vault.set_password(SERVICE, key, serialized)
    # Confirm OS-vault persistence without inspecting/modifying other capability entries.
    stored = vault.get_password(SERVICE, key)
    if stored != serialized:
        raise GoogleReadError("compose_vault_readback_failed")
    try:
        readback = Credentials.from_authorized_user_info(json.loads(stored))
    except Exception:
        raise GoogleReadError("compose_vault_readback_failed") from None
    validate(readback, cid)
    return {
        "requested_scopes": list(SCOPES),
        "granted_scopes": sorted(effective_scopes(credentials)),
        "designated_account_verified": True,
        "windows_vault_readback_verified": True,
        "separate_capability_namespace": SERVICE,
        "existing_capability_entries_modified": False,
        "token_currently_valid": True,
        "refresh_token_present": True,
        "draft_creation_enabled": False,
        "sending_enabled": False,
        "messages_read": 0,
        "drafts_created": 0,
        "attachments_uploaded": 0,
        "emails_sent": 0,
    }
