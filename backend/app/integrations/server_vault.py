"""Opt-in Linux credential storage for the existing vault interface.

Encrypted records and a separately mounted key; never automatically exports Windows secrets.
The hosting cutover must provision ownership and approve the transfer separately.
"""

import hashlib
import os
import stat
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SERVICES = {
    "CareerPilot.ApplicationDatabase.v1",
    "CareerPilot.OutreachDatabase.v1",
    "CareerPilot.Phase4_5.GmailReadOnly.v1",
    "CareerPilot.Phase4_5.GmailDraftOnly.v1",
}


class ServerVault:
    def __init__(self, directory, key_file):
        self.directory, self.key_file = Path(directory), Path(key_file)
        if os.name != "posix":
            raise ValueError("server_vault_requires_posix_permissions")
        self._private(self.directory, directory=True)
        self._private(self.key_file)
        self.key = self.key_file.read_bytes()
        if len(self.key) != 32:
            raise ValueError("server_vault_key_invalid")

    @staticmethod
    def _private(path, *, directory=False):
        info = path.lstat()
        valid_type = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
        if (
            not valid_type
            or path.is_symlink()
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) & 0o077
        ):
            raise ValueError("server_vault_private_owner_required")

    def _binding(self, service, account):
        if service not in SERVICES or not isinstance(account, str) or not account:
            raise ValueError("server_vault_namespace_forbidden")
        aad = (service + "\0" + account).encode()
        return self.directory / (hashlib.sha256(aad).hexdigest() + ".enc"), aad

    def get_password(self, service, account):
        path, aad = self._binding(service, account)
        if not path.exists():
            return None
        self._private(path)
        if path.stat().st_size > 131072:
            raise ValueError("server_vault_record_size")
        raw = path.read_bytes()
        try:
            return AESGCM(self.key).decrypt(raw[:12], raw[12:], aad).decode()
        except Exception:
            raise ValueError("server_vault_integrity_failed") from None

    def set_password(self, service, account, value):
        path, aad = self._binding(service, account)
        if not isinstance(value, str) or len(value.encode()) > 65536:
            raise ValueError("server_vault_record_invalid")
        self._private(self.directory, directory=True)
        if path.exists():
            self._private(path)
        nonce = os.urandom(12)
        raw = nonce + AESGCM(self.key).encrypt(nonce, value.encode(), aad)
        temporary = path.with_suffix("." + os.urandom(12).hex() + ".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            directory = os.open(self.directory, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)
