from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import httpx
import pytest
from app.integrations import gmail_readonly_oauth as gmail
from app.integrations.google_readonly import GoogleReadError
from pydantic import ValidationError


def approval(**changes):
    now = datetime.now(UTC)
    return gmail.ConsentApproval.model_validate(
        {
            "operation": "gmail_readonly_consent_and_account_check",
            "scope_and_browser_approved": True,
            "profile_check_approved": True,
            "expected_account": "internship@example.invalid",
            "valid_from": now - timedelta(minutes=1),
            "expires_at": now + timedelta(minutes=10),
            **changes,
        }
    )


def credentials(**changes):
    defaults = {
        "client_id": "synthetic-client",
        "token_uri": "https://oauth2.googleapis.com/token",
        "scopes": gmail.SCOPES,
        "granted_scopes": None,
        "valid": True,
        "token": "synthetic-token",
        "refresh_token": "synthetic-refresh",
    }
    return MagicMock(**{**defaults, **changes})


@pytest.mark.parametrize(
    "change",
    [
        {"scope_and_browser_approved": False},
        {"profile_check_approved": False},
        {"operation": "read_inbox"},
        {"expected_account": "bad\naddress"},
        {"gmail_send": True},
    ],
)
def test_explicit_approval_schema(change):
    with pytest.raises(ValidationError):
        approval(**change)


@pytest.mark.parametrize(
    "change",
    [
        {"expires_at": datetime(2000, 1, 1, tzinfo=UTC)},
        {"valid_from": datetime(2100, 1, 1, tzinfo=UTC)},
        {"expires_at": datetime(2100, 1, 1)},
    ],
)
def test_bad_approval_stops_before_credentials_or_browser(monkeypatch, change):
    config = MagicMock()
    monkeypatch.setattr(gmail, "client_config", config)
    with pytest.raises(GoogleReadError):
        gmail.authorize(None, approval(**change), None)
    config.assert_not_called()


@pytest.mark.parametrize(
    "status,body,error",
    [
        (200, {"emailAddress": "internship@example.invalid"}, None),
        (200, {"emailAddress": "different@example.invalid"}, "mismatch"),
        (200, {}, "mismatch"),
        (200, [], "check_failed"),
        (403, {}, "check_failed"),
        (302, {}, "check_failed"),
    ],
)
def test_only_profile_get_is_used_and_account_must_match(status, body, error):
    requests = []

    def reply(r):
        requests.append(r)
        return httpx.Response(status, json=body, headers={"Location": "https://example.invalid"})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        if error:
            with pytest.raises(GoogleReadError, match=error):
                gmail.verify_account(credentials(), "internship@example.invalid", client)
        else:
            gmail.verify_account(credentials(), "INTERNSHIP@example.invalid", client)
    assert len(requests) == 1
    r = requests[0]
    assert r.method == "GET" and str(r.url).startswith(gmail.PROFILE_URL)
    assert dict(r.url.params) == {"fields": "emailAddress"}
    assert r.extensions["timeout"]["read"] == 20


def test_profile_size_bound_and_safe_failure():
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 32769))
    ) as client:
        with pytest.raises(GoogleReadError, match="too_large") as e:
            gmail.verify_account(credentials(), "internship@example.invalid", client)
        assert "synthetic-token" not in str(e.value)


@pytest.mark.parametrize(
    "changes",
    [
        {"client_id": "different"},
        {"token_uri": "https://example.invalid/token"},
        {"granted_scopes": [*gmail.SCOPES, "https://www.googleapis.com/auth/gmail.compose"]},
        {"scopes": ["https://www.googleapis.com/auth/gmail.metadata"]},
    ],
)
def test_scope_and_client_binding(changes):
    with pytest.raises(GoogleReadError):
        gmail.validate(credentials(**changes), "synthetic-client")


def setup(monkeypatch, cred):
    monkeypatch.setattr(
        gmail, "client_config", lambda p: {"installed": {"client_id": "synthetic-client"}}
    )
    vault = MagicMock()
    vault.get_password.return_value = "{}"
    monkeypatch.setattr(gmail, "secure_vault", lambda: vault)
    monkeypatch.setattr(gmail.Credentials, "from_authorized_user_info", lambda _: cred)
    return vault


def test_authorize_pkce_and_account_check_before_vault_write(monkeypatch):
    cred = credentials()
    vault = setup(monkeypatch, cred)
    flow = MagicMock()
    flow.run_local_server.return_value = cred
    factory = MagicMock(return_value=flow)
    monkeypatch.setattr(gmail.BoundedInstalledAppFlow, "from_client_config", factory)
    check = MagicMock()
    monkeypatch.setattr(gmail, "verify_account", check)
    gmail.authorize(None, approval(), None)
    assert factory.call_args.kwargs["scopes"] == gmail.SCOPES
    assert factory.call_args.kwargs["autogenerate_code_verifier"] is True
    options = flow.run_local_server.call_args.kwargs
    assert options["host"] == "127.0.0.1" and options["include_granted_scopes"] == "false"
    check.assert_called_once()
    assert vault.set_password.call_args.args[:2] == (
        gmail.SERVICE,
        "synthetic-client:internship@example.invalid",
    )
    vault.get_password.assert_not_called()
    vault.reset_mock()
    check.side_effect = GoogleReadError("gmail_designated_account_mismatch")
    with pytest.raises(GoogleReadError):
        gmail.authorize(None, approval(), None)
    vault.set_password.assert_not_called()


@pytest.mark.parametrize(
    "mode", ["valid", "expired", "forced", "revoked", "missing_refresh", "wrong_account"]
)
def test_load_refresh_is_bounded_isolated_and_fails_closed(monkeypatch, mode):
    cred = credentials(valid=mode not in {"expired", "revoked", "missing_refresh"})
    if mode == "missing_refresh":
        cred.refresh_token = None
    vault = setup(monkeypatch, cred)
    request = MagicMock()
    monkeypatch.setattr(gmail, "Request", lambda: request)

    def refresh(transport):
        transport(url="https://oauth2.googleapis.com/token", method="POST", timeout=999)
        cred.valid = True
        if mode == "revoked":
            raise RuntimeError("private-token-secret")

    cred.refresh.side_effect = refresh
    check = MagicMock()
    monkeypatch.setattr(gmail, "verify_account", check)
    if mode == "wrong_account":
        check.side_effect = GoogleReadError("gmail_designated_account_mismatch")
    if mode in {"revoked", "missing_refresh", "wrong_account"}:
        with pytest.raises(GoogleReadError) as e:
            gmail.load_and_verify(None, "internship@example.invalid", None)
        assert "private-token-secret" not in str(e.value)
        vault.set_password.assert_not_called()
    else:
        _, refreshed = gmail.load_and_verify(
            None, "internship@example.invalid", None, force_refresh=mode == "forced"
        )
        assert refreshed == (mode in {"expired", "forced"})
        if refreshed:
            assert request.call_args.kwargs["timeout"] == 20
            assert vault.set_password.call_args.args[0] == gmail.SERVICE
    vault.get_password.assert_called_once_with(
        gmail.SERVICE, "synthetic-client:internship@example.invalid"
    )
