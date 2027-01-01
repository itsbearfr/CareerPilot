from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from app.integrations.gmail_controlled_read import MessageReadApproval, fetch_approved_messages
from app.integrations.gmail_readonly_oauth import SCOPES
from app.integrations.google_readonly import GoogleReadError
from pydantic import ValidationError


def approval(**changes):
    now = datetime.now(UTC)
    return MessageReadApproval.model_validate(
        {
            "operation": "read_exact_gmail_test_messages",
            "approved": True,
            "expected_account": "internship@example.invalid",
            "targets": [
                {"message_id": "synthetic-message", "expected_thread_id": "synthetic-thread"}
            ],
            "valid_from": now - timedelta(minutes=1),
            "expires_at": now + timedelta(minutes=5),
            **changes,
        }
    )


def token():
    return SimpleNamespace(token="synthetic-token", scopes=SCOPES, granted_scopes=None)


@pytest.mark.parametrize(
    "changes",
    [
        {"approved": False},
        {"targets": []},
        {"targets": [{"message_id": str(i)} for i in range(5)]},
        {"targets": [{"message_id": "x"}, {"message_id": "x"}]},
        {"targets": [{"message_id": "../send"}]},
        {"search_query": "in:inbox"},
    ],
)
def test_approval_must_be_explicit_exact_unique_and_bounded(changes):
    with pytest.raises(ValidationError):
        approval(**changes)


@pytest.mark.parametrize(
    "fault", [None, "account", "message_id", "thread_id", "redirect", "oversize"]
)
def test_only_profile_and_exact_message_gets_are_possible(fault):
    requests = []

    def reply(r):
        requests.append(r)
        assert r.method == "GET"
        if r.url.path.endswith("/profile"):
            return httpx.Response(
                200,
                json={
                    "emailAddress": "wrong@example.invalid"
                    if fault == "account"
                    else "internship@example.invalid"
                },
            )
        assert r.url.path.endswith("/messages/synthetic-message")
        assert r.url.params["format"] == "full"
        if fault == "redirect":
            return httpx.Response(302, headers={"Location": "https://example.invalid"})
        if fault == "oversize":
            return httpx.Response(200, content=b"x" * 2_000_001)
        return httpx.Response(
            200,
            json={
                "id": "wrong" if fault == "message_id" else "synthetic-message",
                "threadId": "wrong" if fault == "thread_id" else "synthetic-thread",
                "labelIds": ["UNREAD"],
                "payload": {"body": {"data": "c3ludGhldGlj"}, "mimeType": "text/plain"},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        if fault:
            with pytest.raises(GoogleReadError):
                fetch_approved_messages(client, token(), approval())
        else:
            result = fetch_approved_messages(client, token(), approval())
            assert result[0]["labelIds"] == ["UNREAD"]
    assert len(requests) == (1 if fault == "account" else 2)


def test_expired_operation_has_no_network_access():
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: pytest.fail("unexpected HTTP"))
    ) as client:
        with pytest.raises(GoogleReadError):
            fetch_approved_messages(
                client, token(), approval(expires_at=datetime(2000, 1, 1, tzinfo=UTC))
            )


def test_explicit_empty_scope_does_not_allow_account_check():
    cred = SimpleNamespace(token="fixture", scopes=SCOPES, granted_scopes=[])
    with httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail("Unexpected GET"))) as c:
        with pytest.raises(GoogleReadError, match="scope_required"):
            fetch_approved_messages(c, cred, approval())


def test_scope_withdrawal_during_profile_check_blocks_message_get():
    cred = SimpleNamespace(token="fixture", scopes=SCOPES, granted_scopes=SCOPES)
    req = approval()

    def respond(r):
        assert r.url.path.endswith("/profile")
        cred.granted_scopes = []
        return httpx.Response(200, json={"emailAddress": req.expected_account})

    with httpx.Client(transport=httpx.MockTransport(respond)) as c:
        with pytest.raises(GoogleReadError, match="scope_required"):
            fetch_approved_messages(c, cred, req)
