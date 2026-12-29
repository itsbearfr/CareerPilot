"""Redacted, read-only connection status. No token loads, refreshes or grants."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from app.dashboard.ownership import namespace, revalidate

SCOPES = {
    "gmail_read": "gmail.readonly",
    "gmail_compose": "gmail.compose",
    "gmail_send": "gmail.send",
    "calendar": "calendar.events.owned",
}
Status = Literal["disconnected", "unavailable", "expired", "insufficient_scope", "available"]


@dataclass(frozen=True, slots=True)
class GrantInfo:
    owner: str
    scopes: frozenset[str]
    expires: datetime

    @classmethod
    def from_credentials(cls, owner, credentials):
        """Use only credentials already validated for the bound provider and account."""
        expiry = credentials.expiry
        if expiry is None or not credentials.token:
            raise ValueError("missing_grant")
        # Google credentials may use naive UTC expiry values.
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=UTC)
        scopes = credentials.granted_scopes
        return cls(
            owner, frozenset((credentials.scopes if scopes is None else scopes) or ()), expiry
        )


def status(record, owner, scope, now) -> Status:
    if record is None:
        return "disconnected"
    if not isinstance(record, GrantInfo):
        return "unavailable"
    if record.owner != owner:
        return "disconnected"
    if record.expires.tzinfo is None:
        return "unavailable"
    if record.expires <= now:
        return "expired"
    if record.scopes != {"https://www.googleapis.com/auth/" + scope}:
        return "insufficient_scope"
    return "available"


def snapshot(app):
    owner = revalidate(namespace(app.state.principal))
    source = app.state.connection_status
    try:
        records = source(owner) if source is not None else {}
        now = datetime.now(UTC)
        result = {k: status(records.get(k), owner, v, now) for k, v in SCOPES.items()}
    except Exception:
        # A missing or broken status source supplies no positive signal.
        result = dict.fromkeys(SCOPES, "unavailable")
    revalidate(owner)
    return result
