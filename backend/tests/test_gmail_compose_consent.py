from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import httpx
import pytest
from app.integrations import gmail_compose_consent as gmail
from app.integrations.google_readonly import GoogleReadError
from pydantic import ValidationError


def approval(**updates):
    now = datetime.now(UTC)
    return gmail.ComposeConsentApproval.model_validate(
        {
            "operation": "gmail_compose_consent_and_account_check",
            "scope_and_browser_approved": True,
            "profile_check_approved": True,
            "expected_account": "internship@example.invalid",
            "valid_from": now - timedelta(minutes=1),
            "expires_at": now + timedelta(minutes=10),
            **updates,
        }
    )


def setup(monkeypatch, **updates):
    cred = MagicMock(
        **{
            "client_id": "synthetic-client",
            "token_uri": "https://oauth2.googleapis.com/token",
            "scopes": gmail.SCOPES,
            "granted_scopes": gmail.SCOPES,
            "valid": True,
            "token": "synthetic-token",
            "refresh_token": "synthetic-refresh",
            **updates,
        }
    )
    cred.to_json.return_value = "{}"
    vault = MagicMock()
    vault.get_password.return_value = "{}"
    monkeypatch.setattr(
        gmail, "client_config", lambda _: {"installed": {"client_id": "synthetic-client"}}
    )
    monkeypatch.setattr(gmail, "secure_vault", lambda: vault)
    monkeypatch.setattr(gmail.Credentials, "from_authorized_user_info", lambda _: cred)
    flow = MagicMock()
    flow.run_local_server.return_value = cred
    factory = MagicMock(return_value=flow)
    monkeypatch.setattr(gmail.BoundedInstalledAppFlow, "from_client_config", factory)
    return vault, factory, flow


@pytest.mark.parametrize(
    "updates",
    [
        {"scope_and_browser_approved": False},
        {"profile_check_approved": False},
        {"draft_creation_authorized": True},
        {"sending_authorized": True},
        {"operation": "gmail_readonly_consent_and_account_check"},
    ],
)
def test_consent_does_not_authorize_writes(updates):
    with pytest.raises(ValidationError):
        approval(**updates)


def test_expired_authorization_stops_before_vault_or_browser(monkeypatch):
    config = MagicMock()
    monkeypatch.setattr(gmail, "client_config", config)
    with pytest.raises(GoogleReadError):
        gmail.authorize(None, approval(expires_at=datetime(2000, 1, 1, tzinfo=UTC)), None)
    config.assert_not_called()


def test_exact_compose_profile_get_and_separate_vault_readback(monkeypatch):
    vault, factory, flow = setup(monkeypatch)
    calls = []

    def handler(request):
        calls.append(request)
        assert request.method == "GET" and request.url.path == "/gmail/v1/users/me/profile"
        assert request.url.params["fields"] == "emailAddress"
        return httpx.Response(200, json={"emailAddress": "internship@example.invalid"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = gmail.authorize(None, approval(), client)
    assert len(calls) == 1
    assert result["granted_scopes"] == list(gmail.SCOPES)
    assert result["windows_vault_readback_verified"] and not result["draft_creation_enabled"]
    assert not result["sending_enabled"] and result["drafts_created"] == result["emails_sent"] == 0
    assert factory.call_args.kwargs["autogenerate_code_verifier"]
    assert factory.call_args.kwargs["scopes"] == gmail.SCOPES
    options = flow.run_local_server.call_args.kwargs
    assert options["host"] == "127.0.0.1" and options["include_granted_scopes"] == "false"
    assert options["timeout_seconds"] == 300
    key = ("CareerPilot.Phase4_5.GmailDraftOnly.v1", "synthetic-client:internship@example.invalid")
    vault.set_password.assert_called_once_with(*key, "{}")
    vault.get_password.assert_called_once_with(*key)


@pytest.mark.parametrize(
    "updates",
    [
        {"granted_scopes": ["https://www.googleapis.com/auth/gmail.modify"]},
        {"granted_scopes": [*gmail.SCOPES, "https://www.googleapis.com/auth/gmail.readonly"]},
        {"valid": False},
        {"refresh_token": None},
        {"client_id": "different-client"},
        {"token_uri": "https://example.invalid/token"},
    ],
)
def test_unexpected_credentials_rejected_before_profile_or_storage(monkeypatch, updates):
    vault, _, _ = setup(monkeypatch, **updates)
    check = MagicMock()
    monkeypatch.setattr(gmail, "verify_account", check)
    with pytest.raises(GoogleReadError):
        gmail.authorize(None, approval(), None)
    check.assert_not_called()
    vault.set_password.assert_not_called()


def test_wrong_account_not_stored(monkeypatch):
    vault, _, _ = setup(monkeypatch)
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"emailAddress": "different@example.invalid"})
        )
    ) as client:
        with pytest.raises(GoogleReadError, match="account_mismatch"):
            gmail.authorize(None, approval(), client)
    vault.set_password.assert_not_called()


def test_vault_readback_failure_is_not_success(monkeypatch):
    vault, _, _ = setup(monkeypatch)
    vault.get_password.return_value = None
    monkeypatch.setattr(gmail, "verify_account", MagicMock())
    with pytest.raises(GoogleReadError, match="vault_readback_failed"):
        gmail.authorize(None, approval(), None)
