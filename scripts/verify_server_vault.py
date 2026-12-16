"""Offline synthetic Linux credential-store checks; never reads or exports real credentials."""

import tempfile
from pathlib import Path

from app.integrations.server_vault import ServerVault


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        key = root / "key"
        key.write_bytes(b"s" * 32)
        key.chmod(0o600)
        vault = ServerVault(root, key)
        service = "CareerPilot.Phase4_5.GmailReadOnly.v1"
        assert vault.get_password(service, "synthetic-account") is None
        vault.set_password(service, "synthetic-account", "synthetic-refresh-value")
        assert vault.get_password(service, "synthetic-account") == "synthetic-refresh-value"
        files = list(root.glob("*.enc"))
        assert len(files) == 1 and b"synthetic-refresh-value" not in files[0].read_bytes()
        # New instance models restart recovery; refreshed record replaces atomically.
        recovered = ServerVault(root, key)
        recovered.set_password(service, "synthetic-account", "synthetic-refreshed-value")
        assert vault.get_password(service, "synthetic-account") == "synthetic-refreshed-value"
        tampered = files[0].read_bytes()
        files[0].write_bytes(tampered[:-1] + bytes([tampered[-1] ^ 1]))
        try:
            recovered.get_password(service, "synthetic-account")
            raise AssertionError("tampered record accepted")
        except ValueError:
            pass
        key.chmod(0o644)
        try:
            ServerVault(root, key)
            raise AssertionError("public key file accepted")
        except ValueError:
            pass
        try:
            vault.get_password("unapproved-service", "synthetic-account")
            raise AssertionError("unsupported namespace accepted")
        except ValueError:
            pass
    print(
        "Linux synthetic vault: encryption, refresh replacement, restart, tamper, "
        "permissions and namespace checks passed; real credentials accessed=0"
    )


if __name__ == "__main__":
    main()
