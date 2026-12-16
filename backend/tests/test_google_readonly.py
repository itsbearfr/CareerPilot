import hashlib
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from app.integrations import google_readonly as google
from app.matching.inputs import PrivateBundle, validate_sources
from app.matching.providers import ModelError, OpenAIProvider


def resources():
    return {role + "_file_id": role + "_synthetic_id" for role in google.ROLES}


def test_reads_only_three_allowlisted_docs_with_get():
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "documentId": request.url.path.rsplit("/", 1)[1],
                "revisionId": "synthetic-revision",
                "tabs": [
                    {
                        "documentTab": {
                            "body": {
                                "content": [
                                    {
                                        "paragraph": {
                                            "elements": [{"textRun": {"content": "Approved text"}}]
                                        }
                                    }
                                ]
                            }
                        }
                    }
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        snapshots = google.read_documents(resources(), SimpleNamespace(token="synthetic"), client)
    assert set(snapshots) == set(google.ROLES)
    assert len(requests) == 3
    assert all(r.method == "GET" and r.url.host == "docs.googleapis.com" for r in requests)
    assert all(s["text"] == "Approved text" for s in snapshots.values())
    assert all(s["access"] == "careerpilot_independent_oauth" for s in snapshots.values())


@pytest.mark.parametrize(
    "status,body", [(403, {}), (302, {}), (200, []), (200, {"documentId": "wrong"})]
)
def test_google_errors_stop_without_partial_results_or_raw_body(status, body):
    def respond(request):
        return httpx.Response(status, json=body, headers={"Location": "https://evil.invalid"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(google.GoogleReadError) as exc:
            google.read_documents(resources(), SimpleNamespace(token="synthetic-secret"), client)
    assert "synthetic-secret" not in str(exc.value)
    assert "wrong" not in str(exc.value)


def test_paths_ids_scopes_and_credential_ownership(tmp_path):
    with pytest.raises(google.GoogleReadError):
        google.private_path(tmp_path / "public.json", tmp_path)
    assert google.private_path(tmp_path / "private" / "input.json", tmp_path)
    client = MagicMock()
    invalid = resources()
    invalid["candidate_profile_file_id"] = "https://evil.invalid"
    with pytest.raises(google.GoogleReadError):
        google.read_documents(invalid, SimpleNamespace(token="synthetic"), client)
    client.stream.assert_not_called()
    credentials = SimpleNamespace(
        client_id="own-client",
        token_uri="https://oauth2.googleapis.com/token",
        scopes=google.SCOPES,
        granted_scopes=None,
    )
    google.validate_credentials(credentials, "own-client")
    with pytest.raises(google.GoogleReadError, match="mismatch"):
        google.validate_credentials(credentials, "other-client")
    credentials.granted_scopes = [*google.SCOPES, "https://www.googleapis.com/auth/gmail.send"]
    with pytest.raises(google.GoogleReadError, match="scopes"):
        google.validate_credentials(credentials, "own-client")


def test_plaintext_keyring_is_rejected(monkeypatch):
    monkeypatch.setattr(google.keyring, "get_keyring", lambda: SimpleNamespace())
    with pytest.raises(google.GoogleReadError, match="credential_vault"):
        google.secure_vault()


@pytest.mark.parametrize("namespace", [None, google.INTEGRATION_SERVICE])
def test_authorization_uses_pkce_loopback_and_os_vault(monkeypatch, namespace):
    config = {"installed": {"client_id": "own-client"}}
    monkeypatch.setattr(google, "client_config", lambda _: config)
    vault = MagicMock()
    monkeypatch.setattr(google, "secure_vault", lambda: vault)
    credentials = MagicMock(
        client_id="own-client",
        token_uri="https://oauth2.googleapis.com/token",
        scopes=google.SCOPES,
        granted_scopes=None,
    )
    credentials.to_json.return_value = "synthetic-token-json"
    flow = MagicMock()
    flow.run_local_server.return_value = credentials
    factory = MagicMock(return_value=flow)
    monkeypatch.setattr(google.InstalledAppFlow, "from_client_config", factory)
    if namespace is None:
        google.authorize(None)
    else:
        google.authorize(None, vault_service=namespace)
    assert factory.call_args.kwargs["autogenerate_code_verifier"] is True
    assert factory.call_args.kwargs["scopes"] == google.SCOPES
    options = flow.run_local_server.call_args.kwargs
    assert options["host"] == "127.0.0.1" and options["port"] == 0
    assert options["include_granted_scopes"] == "false"
    assert options["timeout_seconds"] == 300
    vault.set_password.assert_called_once_with(
        namespace or google.SERVICE, "own-client", "synthetic-token-json"
    )


def test_unknown_namespace_rejected_before_reading_credentials(monkeypatch):
    client_reader = MagicMock()
    monkeypatch.setattr(google, "client_config", client_reader)
    with pytest.raises(google.GoogleReadError, match="unexpected_credential_namespace"):
        google.authorize(None, vault_service="unapproved-service")
    client_reader.assert_not_called()
    with pytest.raises(google.GoogleReadError, match="unexpected_credential_namespace"):
        google.load_credentials(None, vault_service="unapproved-service")
    client_reader.assert_not_called()


@pytest.mark.parametrize("namespace", [google.SERVICE, google.INTEGRATION_SERVICE])
@pytest.mark.parametrize("refresh", [False, True])
def test_load_uses_only_selected_vault_and_bounds_refresh(monkeypatch, namespace, refresh):
    monkeypatch.setattr(
        google, "client_config", lambda _: {"installed": {"client_id": "own-client"}}
    )
    vault = MagicMock()
    vault.get_password.return_value = "{}"
    monkeypatch.setattr(google, "secure_vault", lambda: vault)
    credentials = MagicMock(
        client_id="own-client",
        token_uri="https://oauth2.googleapis.com/token",
        scopes=google.SCOPES,
        granted_scopes=None,
        valid=not refresh,
    )
    credentials.to_json.return_value = "synthetic-refreshed"
    request = MagicMock()
    monkeypatch.setattr(google, "Request", lambda: request)
    credentials.refresh.side_effect = lambda transport: transport(
        url="https://oauth2.googleapis.com/token", method="POST", timeout=500
    )
    monkeypatch.setattr(google.Credentials, "from_authorized_user_info", lambda _: credentials)
    assert google.load_credentials(None, vault_service=namespace) is credentials
    vault.get_password.assert_called_once_with(namespace, "own-client")
    if refresh:
        assert request.call_args.kwargs["timeout"] == 20
        vault.set_password.assert_called_once_with(namespace, "own-client", "synthetic-refreshed")
    else:
        request.assert_not_called()
        vault.set_password.assert_not_called()


def test_token_exchange_has_a_network_timeout(monkeypatch):
    fetch = MagicMock(return_value={"access_token": "synthetic"})
    monkeypatch.setattr(google.InstalledAppFlow, "fetch_token", fetch)
    flow = object.__new__(google.BoundedInstalledAppFlow)
    flow.fetch_token(code="synthetic-code")
    assert fetch.call_args.kwargs["timeout"] == 20


def test_nested_tabs_and_tables_are_read_without_following_links():
    document = {
        "tabs": [
            {
                "documentTab": {"body": {"table": [{"textRun": {"content": "First "}}]}},
                "childTabs": [
                    {
                        "documentTab": {
                            "body": {"textRun": {"content": "Second https://example.invalid"}}
                        }
                    }
                ],
            }
        ]
    }
    assert google.document_text(document) == "First Second https://example.invalid"


def test_oversized_document_is_rejected():
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 2_000_001))
    ) as client:
        with pytest.raises(google.GoogleReadError, match="document_too_large"):
            google.read_documents(resources(), SimpleNamespace(token="synthetic"), client)


def test_invalid_oauth_config_is_safe(tmp_path):
    path = tmp_path / "client.json"
    for data in (
        [],
        {"installed": {"client_secret": "private-secret"}},
        {"installed": {"auth_uri": "https://evil.invalid"}},
    ):
        path.write_text(json.dumps(data))
        with pytest.raises(google.GoogleReadError, match="invalid_desktop_oauth_client"):
            google.client_config(path)


def test_revoked_consent_fails_closed_without_revealing_tokens(monkeypatch):
    monkeypatch.setattr(
        google, "client_config", lambda _: {"installed": {"client_id": "own-client"}}
    )
    vault = MagicMock()
    vault.get_password.return_value = "{}"
    monkeypatch.setattr(google, "secure_vault", lambda: vault)
    credentials = MagicMock(
        client_id="own-client",
        token_uri="https://oauth2.googleapis.com/token",
        scopes=google.SCOPES,
        granted_scopes=None,
        valid=False,
    )
    credentials.refresh.side_effect = RuntimeError("sensitive-token")
    monkeypatch.setattr(google.Credentials, "from_authorized_user_info", lambda _: credentials)
    with pytest.raises(google.GoogleReadError, match="oauth_refresh_failed_reauthorize") as exc:
        google.load_credentials(None)
    assert "sensitive-token" not in str(exc.value)
    vault.set_password.assert_not_called()


@pytest.mark.parametrize("fault", [None, "stale", "hash", "quote", "connector", "missing"])
def test_source_provenance_and_freshness(fault):
    now = datetime(2026, 11, 30, tzinfo=UTC)
    text = "Approved synthetic campaign"
    digest = hashlib.sha256(text.encode()).hexdigest()
    snapshots = {
        role: {
            "document_id": role,
            "text": text,
            "sha256": digest,
            "retrieved_at": now.isoformat(),
            "access": "careerpilot_independent_oauth",
        }
        for role in google.ROLES
    }
    bundle = PrivateBundle.model_validate(
        {
            "candidate": {"candidate_ref": "synthetic"},
            "campaign": {
                "campaign_id": "synthetic",
                "track": "summer",
                "domains": ["Software Engineering"],
            },
            "campaign_evidence": [
                {
                    "document_id": google.ROLES[0],
                    "snapshot_sha256": digest,
                    "quote": "Approved synthetic campaign",
                }
            ],
        }
    )
    first = snapshots[google.ROLES[0]]
    if fault == "stale":
        first["retrieved_at"] = (now - timedelta(hours=25)).isoformat()
    if fault == "hash":
        first["text"] = "changed"
    if fault == "quote":
        bundle.campaign_evidence[0].quote = "invented"
    if fault == "connector":
        first["access"] = "codex_connector"
    if fault == "missing":
        del snapshots[google.ROLES[-1]]
    if fault:
        with pytest.raises(ValueError):
            validate_sources(bundle, snapshots, set(google.ROLES), now)
    else:
        validate_sources(bundle, snapshots, set(google.ROLES), now)


@pytest.mark.parametrize(
    "body",
    [[], {"choices": []}, {"choices": [{"message": {"content": "bad"}, "finish_reason": "stop"}]}],
)
def test_malformed_model_responses_are_safe(body):
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))
    ) as client:
        with pytest.raises(ModelError):
            OpenAIProvider("synthetic-key", "synthetic-model", client).assess({}, {})
