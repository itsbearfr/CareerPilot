import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx
import keyring
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ("https://www.googleapis.com/auth/documents.readonly",)
SERVICE = "CareerPilot.GoogleDocs.ReadOnly.v1"
INTEGRATION_SERVICE = "CareerPilot.Phase4_5.GoogleDocs.ReadOnly.v1"
ROLES = ("campaign_configuration", "candidate_profile", "application_answers")


class BoundedInstalledAppFlow(InstalledAppFlow):
    def fetch_token(self, **kwargs):
        # The library's callback timeout does not bound the token HTTP exchange.
        kwargs.setdefault("timeout", 20)
        return super().fetch_token(**kwargs)


class GoogleReadError(Exception):
    pass


def private_path(path: Path, root: Path) -> Path:
    path = path.resolve()
    if not path.is_relative_to((root / "private").resolve()):
        raise GoogleReadError("private_storage_required")
    return path


def secure_vault():
    directory = os.environ.get("CAREERPILOT_SERVER_VAULT_DIR")
    key_file = os.environ.get("CAREERPILOT_SERVER_VAULT_KEY_FILE")
    if directory or key_file:
        if not directory or not key_file:
            raise GoogleReadError("server_vault_configuration_incomplete")
        from app.integrations.server_vault import ServerVault

        return ServerVault(directory, key_file)
    backend = keyring.get_keyring()
    if type(backend).__module__ not in {
        "keyring.backends.Windows",
        "keyring.backends.macOS",
        "keyring.backends.SecretService",
    }:
        raise GoogleReadError("supported_os_credential_vault_required")
    return backend


def client_config(path: Path) -> dict:
    try:
        data = json.loads(path.read_text("utf-8"))
        installed = data["installed"]
        if installed["auth_uri"] != "https://accounts.google.com/o/oauth2/auth":
            raise ValueError()
        if installed["token_uri"] != "https://oauth2.googleapis.com/token":
            raise ValueError()
        if not installed["client_id"].endswith(".apps.googleusercontent.com"):
            raise ValueError()
        if not isinstance(installed.get("client_secret"), str) or not installed["client_secret"]:
            raise ValueError()
        return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise GoogleReadError("invalid_desktop_oauth_client") from None


def effective_scopes(credentials):
    """Only an omitted grant field can fall back to the stored OAuth scope list."""
    granted = credentials.granted_scopes
    scopes = credentials.scopes if granted is None else granted
    if not isinstance(scopes, (tuple, list, set, frozenset)) or not all(
        isinstance(s, str) and s for s in scopes
    ):
        return frozenset()
    return frozenset(scopes)


def validate_credentials(credentials, expected_client_id):
    if (
        credentials.client_id != expected_client_id
        or credentials.token_uri != "https://oauth2.googleapis.com/token"
    ):
        raise GoogleReadError("credential_client_mismatch")
    granted = effective_scopes(credentials)
    if granted != set(SCOPES):
        raise GoogleReadError("unexpected_oauth_scopes")


def authorize(path: Path, *, vault_service=SERVICE):
    if vault_service not in {SERVICE, INTEGRATION_SERVICE}:
        raise GoogleReadError("unexpected_credential_namespace")
    config = client_config(path)
    vault = secure_vault()
    flow = BoundedInstalledAppFlow.from_client_config(
        config, scopes=SCOPES, autogenerate_code_verifier=True
    )
    # Library verifies OAuth state and PKCE; loopback callback, no browser/session extraction.
    credentials = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        open_browser=True,
        timeout_seconds=300,
        authorization_prompt_message="Complete consent in your browser for CareerPilot.",
        success_message="CareerPilot read-only consent completed. You may close this tab.",
        prompt="consent",
        access_type="offline",
        include_granted_scopes="false",
    )
    validate_credentials(credentials, config["installed"]["client_id"])
    vault.set_password(vault_service, credentials.client_id, credentials.to_json())


def load_credentials(path: Path, *, vault_service=SERVICE):
    if vault_service not in {SERVICE, INTEGRATION_SERVICE}:
        raise GoogleReadError("unexpected_credential_namespace")
    config = client_config(path)
    client_id = config["installed"]["client_id"]
    vault = secure_vault()
    stored = vault.get_password(vault_service, client_id)
    if not stored:
        raise GoogleReadError("careerpilot_consent_required")
    credentials = Credentials.from_authorized_user_info(json.loads(stored))
    validate_credentials(credentials, client_id)
    if not credentials.valid:
        if not credentials.refresh_token:
            raise GoogleReadError("careerpilot_consent_required")
        try:
            request = Request()
            credentials.refresh(lambda **kwargs: request(**{**kwargs, "timeout": 20}))
        except Exception:
            raise GoogleReadError("oauth_refresh_failed_reauthorize") from None
        validate_credentials(credentials, client_id)
        vault.set_password(vault_service, client_id, credentials.to_json())
    return credentials


def document_text(document: dict) -> str:
    parts = []

    def walk(value):
        if isinstance(value, dict):
            if "textRun" in value:
                parts.append(value["textRun"].get("content", ""))
            for key, child in value.items():
                if key != "textRun":
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    # Include nested tabs and table cells. Do not fetch links embedded in text.
    walk(document.get("tabs") or {"body": document.get("body", {})})
    return "".join(parts)


def read_documents(resources: dict, credentials, client: httpx.Client) -> dict:
    if not credentials.token:
        raise GoogleReadError("careerpilot_consent_required")
    ids = {role: resources.get(role + "_file_id") for role in ROLES}
    if (
        any(
            not isinstance(i, str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", i)
            for i in ids.values()
        )
        or len(set(ids.values())) != 3
    ):
        raise GoogleReadError("three_distinct_document_ids_required")
    snapshots = {}
    for role, doc_id in ids.items():
        try:
            with client.stream(
                "GET",
                f"https://docs.googleapis.com/v1/documents/{doc_id}",
                params={
                    "includeTabsContent": "true",
                    "suggestionsViewMode": "PREVIEW_WITHOUT_SUGGESTIONS",
                },
                headers={"Authorization": f"Bearer {credentials.token}"},
                timeout=20,
                follow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise GoogleReadError(f"document_read_http_{response.status_code}")
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 2_000_000:
                        raise GoogleReadError("document_too_large")
                data = json.loads(body)
            if data.get("documentId") != doc_id:
                raise GoogleReadError("document_identity_mismatch")
            text = document_text(data)
            if not text.strip():
                raise GoogleReadError("document_text_missing")
            snapshots[role] = {
                "document_id": doc_id,
                "revision_id": data.get("revisionId"),
                "sha256": hashlib.sha256(text.encode()).hexdigest(),
                "text": text,
                "retrieved_at": datetime.now(UTC).isoformat(),
                "access": "careerpilot_independent_oauth",
                "title": data.get("title"),
            }
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            raise GoogleReadError("document_read_failed") from None
    return snapshots
