"""Explicit per-file Sheets capability; never reads or writes Docs vault entries."""

import json

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.integrations.google_readonly import (
    BoundedInstalledAppFlow,
    GoogleReadError,
    client_config,
    secure_vault,
)

SCOPES = ("https://www.googleapis.com/auth/drive.file",)
SERVICE = "CareerPilot.Phase4_5.SheetsSandbox.v1"


def validate(credentials, client_id):
    if (
        credentials.client_id != client_id
        or credentials.token_uri != "https://oauth2.googleapis.com/token"
        or set(credentials.granted_scopes or credentials.scopes or []) != set(SCOPES)
    ):
        raise GoogleReadError("unexpected_sheets_credential")


def authorize(path):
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
        authorization_prompt_message="Complete CareerPilot per-file consent in the browser.",
        success_message=(
            "CareerPilot sandbox spreadsheet consent completed. You may close this tab."
        ),
        prompt="consent",
        access_type="offline",
        include_granted_scopes="false",
    )
    validate(credentials, config["installed"]["client_id"])
    vault.set_password(SERVICE, credentials.client_id, credentials.to_json())


def load(path):
    config = client_config(path)
    cid = config["installed"]["client_id"]
    vault = secure_vault()
    stored = vault.get_password(SERVICE, cid)
    if not stored:
        raise GoogleReadError("sheets_consent_required")
    credentials = Credentials.from_authorized_user_info(json.loads(stored))
    validate(credentials, cid)
    if not credentials.valid:
        try:
            request = Request()
            credentials.refresh(lambda **kwargs: request(**{**kwargs, "timeout": 20}))
        except Exception:
            raise GoogleReadError("sheets_refresh_failed") from None
        validate(credentials, cid)
        vault.set_password(SERVICE, cid, credentials.to_json())
    return credentials
