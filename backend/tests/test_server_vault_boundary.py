import pytest
from app.integrations.google_readonly import GoogleReadError, secure_vault


def test_partial_server_configuration_never_falls_back_to_another_vault(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_SERVER_VAULT_DIR", "/synthetic/vault")
    monkeypatch.delenv("CAREERPILOT_SERVER_VAULT_KEY_FILE", raising=False)
    with pytest.raises(GoogleReadError, match="configuration_incomplete"):
        secure_vault()


def test_server_backend_is_explicit_and_uses_no_os_credentials(monkeypatch):
    from app.integrations import server_vault

    calls = []
    sentinel = object()

    def factory(directory, key_file):
        calls.append((directory, key_file))
        return sentinel

    monkeypatch.setenv("CAREERPILOT_SERVER_VAULT_DIR", "/synthetic/vault")
    monkeypatch.setenv("CAREERPILOT_SERVER_VAULT_KEY_FILE", "/synthetic/key")
    monkeypatch.setattr(server_vault, "ServerVault", factory)
    assert secure_vault() is sentinel
    assert calls == [("/synthetic/vault", "/synthetic/key")]
