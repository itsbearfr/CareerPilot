import base64
import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from app.integrations import gmail_draft_only as gmail
from app.integrations.google_readonly import GoogleReadError
from app.models import CommunicationEvent, CommunicationOutbox, Outreach
from app.outreach import controlled_draft as service
from app.outreach.domain import CommunicationError
from app.outreach.draft_preparation import package_hash
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from test_draft_preparation import proposal
from test_outreach_postgres import db  # noqa: F401

PDF = b"%PDF- synthetic attachment test bytes %%EOF"


def inputs():
    p = proposal(
        attachment={
            "family": "ai",
            "filename": "synthetic.pdf",
            "status": "verified",
            "sha256": hashlib.sha256(PDF).hexdigest(),
            "size_bytes": len(PDF),
        }
    )
    now = datetime.now(UTC)
    a = service.DraftApproval(
        operation="create_one_reviewed_gmail_draft",
        account=p.sender,
        recipient=p.recipient,
        package_sha256=package_hash(p),
        attachment_filename=p.attachment.filename,
        approved=True,
        starts_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(hours=1),
    )
    return p, a


def credentials(**updates):
    return MagicMock(
        **{
            "scopes": gmail.SCOPES,
            "granted_scopes": gmail.SCOPES,
            "valid": True,
            "token": "synthetic-token",
            "client_id": "synthetic-client",
            "token_uri": "https://oauth2.googleapis.com/token",
            "refresh_token": "synthetic-refresh",
            **updates,
        }
    )


class Server:
    def __init__(self):
        self.raw = None
        self.posts = 0
        self.reads = 0
        self.searches = 0
        self.failure = None
        self.duplicates = False
        self.corrupt = False
        self.lock = threading.Lock()

    def handler(self, request):
        path = request.url.path
        if request.method == "POST" and path.endswith("/drafts"):
            with self.lock:
                self.posts += 1
                if self.failure != "before":
                    self.raw = json.loads(request.content)["message"]["raw"]
            if self.failure in {"before", "after"}:
                raise httpx.ReadTimeout("synthetic")
            return httpx.Response(200, json={"id": "draft-1", "message": {"id": "message-1"}})
        if request.method == "GET" and path.endswith("/drafts/draft-1"):
            self.reads += 1
            return httpx.Response(
                200,
                json={
                    "id": "draft-1",
                    "message": {
                        "id": "message-1",
                        "labelIds": ["DRAFT"],
                        "raw": "bad" if self.corrupt else self.raw,
                    },
                },
            )
        if request.method == "GET" and path.endswith("/drafts"):
            self.searches += 1
            assert request.url.params["q"].startswith("rfc822msgid:careerpilot-")
            assert request.url.params["maxResults"] == "2"
            rows = [{"id": "draft-1", "message": {"id": "message-1"}}] if self.raw else []
            return httpx.Response(200, json={"drafts": rows * 2 if self.duplicates else rows})
        raise AssertionError("Unapproved endpoint")

    def adapter(self):
        return gmail.DraftOnlyGmail(
            httpx.Client(transport=httpx.MockTransport(self.handler)), credentials()
        )


def test_exact_mime_roundtrip_and_attachment_binding():
    p, a = inputs()
    marker = "<careerpilot-" + service.operation_key(a.account) + "@careerpilot.invalid>"
    raw = gmail.mime_bytes(p, PDF, marker)
    resource = {
        "id": "d1",
        "message": {
            "id": "m1",
            "labelIds": ["DRAFT"],
            "raw": base64.urlsafe_b64encode(raw).decode(),
        },
    }
    r = gmail.verify_resource(resource, p, marker, "d1", "m1")
    assert (
        r["package_hash"] == a.package_sha256
        and r["attachment_sha256"] == hashlib.sha256(PDF).hexdigest()
    )
    for changed in [
        p.model_copy(update={"subject": "Changed"}),
        p.model_copy(update={"body": p.body + " "}),
        p.model_copy(update={"recipient": "another@example.invalid"}),
    ]:
        with pytest.raises(CommunicationError):
            gmail.verify_resource(resource, changed, marker)
    with pytest.raises(CommunicationError):
        gmail.mime_bytes(p, PDF + b"changed", marker)
    resource["message"]["labelIds"] = ["SENT"]
    with pytest.raises(CommunicationError):
        gmail.verify_resource(resource, p, marker)


@pytest.mark.parametrize(
    "change", ["normalized", "unbound", "wrong_id", "missing", "duplicate", "body"]
)
def test_gmail_assigned_mime_id_requires_persisted_identity_and_exact_content(change):
    p, a = inputs()
    marker = "<careerpilot-" + service.operation_key(a.account) + "@careerpilot.invalid>"
    parsed = BytesParser(policy=policy.SMTP).parsebytes(gmail.mime_bytes(p, PDF, marker))
    parsed.replace_header("Message-ID", "<synthetic-server-assigned@example.invalid>")
    if change == "missing":
        del parsed["Message-ID"]
    if change == "duplicate":
        parsed._headers.append(("Message-ID", "<another@example.invalid>"))
    if change == "body":
        next(parsed.iter_parts()).set_content("changed body")
    resource = {
        "id": "d1",
        "message": {
            "id": "m1",
            "labelIds": ["DRAFT"],
            "raw": base64.urlsafe_b64encode(parsed.as_bytes()).decode(),
        },
    }
    ids = {} if change == "unbound" else {"draft_id": "d1", "message_id": "m1"}
    if change == "wrong_id":
        ids["message_id"] = "wrong"
    if change == "normalized":
        result = gmail.verify_resource(resource, p, marker, **ids)
        assert not result["marker_exact"] and result["recipient_subject_body_exact"]
    else:
        with pytest.raises(CommunicationError):
            gmail.verify_resource(resource, p, marker, **ids)


@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", "/messages/send"),
        ("POST", "/drafts/send"),
        ("POST", "/batch"),
        ("DELETE", "/drafts/draft-1"),
        ("PUT", "/drafts/draft-1"),
        ("GET", "/messages"),
        ("GET", "/drafts"),
        ("GET", "/drafts/send"),
        ("POST", "/drafts/../messages/send"),
    ],
)
def test_send_and_unbounded_operations_blocked_before_http(method, path):
    server = Server()
    api = server.adapter()
    with pytest.raises(CommunicationError):
        api._request(method, path)
    assert server.posts == server.reads == server.searches == 0


def test_no_second_post_even_after_timeout():
    server = Server()
    server.failure = "before"
    api = server.adapter()
    with pytest.raises(CommunicationError):
        api.create(b"synthetic")
    with pytest.raises(CommunicationError):
        api.create(b"synthetic")
    assert server.posts == 1


@pytest.mark.parametrize(
    "changes",
    [{"owner": "bear"}, {"max_drafts": 2}, {"sending_authorized": True}, {"approved": False}],
)
def test_owner_and_one_draft_no_send_approval(changes):
    _, a = inputs()
    with pytest.raises(ValidationError):
        service.DraftApproval.model_validate({**a.model_dump(), **changes})


def test_expired_and_tampered_package_approval():
    p, a = inputs()
    with pytest.raises(CommunicationError):
        a.bind(p.model_copy(update={"body": "different"}), PDF)
    with pytest.raises(CommunicationError):
        a.model_copy(update={"expires_at": datetime(2000, 1, 1, tzinfo=UTC)}).bind(p, PDF)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://localhost/careerpilot",
        "postgresql://localhost/careerpilot_integration_sandbox",
        "postgresql://remote.invalid/careerpilot_gmail_review",
        "sqlite:///careerpilot_test",
    ],
)
def test_isolation(url):
    with pytest.raises(CommunicationError):
        service.isolated(SimpleNamespace(get_bind=lambda: SimpleNamespace(url=make_url(url))))


@pytest.mark.parametrize("mode", ["valid", "expired", "revoked", "wrong_scope", "wrong_account"])
def test_token_refresh_account_and_scope_checks(monkeypatch, mode):
    _, a = inputs()
    cred = credentials(valid=mode not in {"expired", "revoked"})
    if mode == "wrong_scope":
        cred.granted_scopes = ["https://www.googleapis.com/auth/gmail.modify"]
    vault = MagicMock()
    vault.get_password.return_value = "{}"
    monkeypatch.setattr(
        gmail, "client_config", lambda _: {"installed": {"client_id": "synthetic-client"}}
    )
    monkeypatch.setattr(gmail, "secure_vault", lambda: vault)
    monkeypatch.setattr(gmail.Credentials, "from_authorized_user_info", lambda _: cred)
    request = MagicMock()
    monkeypatch.setattr(gmail, "Request", lambda: request)

    def refresh(callback):
        callback(url="https://oauth2.googleapis.com/token", method="POST", timeout=999)
        if mode == "revoked":
            raise RuntimeError("private-secret")
        cred.valid = True

    cred.refresh.side_effect = refresh
    check = MagicMock()
    if mode == "wrong_account":
        check.side_effect = GoogleReadError("account_mismatch")
    monkeypatch.setattr(gmail, "verify_account", check)
    if mode in {"revoked", "wrong_scope", "wrong_account"}:
        with pytest.raises(GoogleReadError) as e:
            gmail.load_credentials(None, a, None)
        assert "private-secret" not in str(e.value)
        vault.set_password.assert_not_called()
    else:
        _, refreshed = gmail.load_credentials(None, a, None)
        assert refreshed == (mode == "expired")
        if refreshed:
            assert request.call_args.kwargs["timeout"] == 20
    assert vault.get_password.call_args.args[0] == gmail.SERVICE


@pytest.mark.integration
def test_create_replay_uses_same_ids_and_no_extra_events(db):  # noqa: F811
    p, a = inputs()
    server = Server()
    first = service.run(db, p, PDF, a, server.adapter())
    with db() as s:
        before = s.scalar(select(func.count()).select_from(CommunicationEvent))
    second = service.run(db, p, PDF, a, server.adapter())
    assert first["draft_id"] == second["draft_id"] and second["replay"] and server.posts == 1
    with db() as s:
        assert s.scalar(select(func.count()).select_from(CommunicationEvent)) == before
        rows = s.scalars(select(CommunicationOutbox)).all()
        assert len(rows) == 1 and rows[0].status == "verified" and rows[0].kind == "draft"
        assert p.sender not in json.dumps(rows[0].payload)
    # A changed recipient/package cannot create a second draft in the same milestone.
    changed = p.model_copy(update={"body": "another inquiry"})
    changed_a = a.model_copy(update={"package_sha256": package_hash(changed)})
    with pytest.raises(CommunicationError):
        service.run(db, changed, PDF, changed_a, server.adapter())
    assert server.posts == 1


@pytest.mark.integration
@pytest.mark.parametrize("outcome", ["after", "before", "duplicates"])
def test_uncertain_creation_reconciliation_never_posts_again(db, outcome):  # noqa: F811
    p, a = inputs()
    server = Server()
    server.failure = "before" if outcome == "before" else "after"
    with pytest.raises(CommunicationError):
        service.run(db, p, PDF, a, server.adapter())
    server.failure = None
    server.duplicates = outcome == "duplicates"
    if outcome == "after":
        assert service.run(db, p, PDF, a, server.adapter())["replay"]
    else:
        with pytest.raises(CommunicationError):
            service.run(db, p, PDF, a, server.adapter())
    assert server.posts == 1 and server.searches == 1


@pytest.mark.integration
def test_database_failure_after_post_recovers_via_exact_marker(db, monkeypatch):  # noqa: F811
    p, a = inputs()
    server = Server()
    original = service.persist

    def fail_once(sessions, key, status, receipt=None):
        if status == "created":
            raise RuntimeError("synthetic database interruption")
        return original(sessions, key, status, receipt)

    monkeypatch.setattr(service, "persist", fail_once)
    with pytest.raises(CommunicationError):
        service.run(db, p, PDF, a, server.adapter())
    monkeypatch.setattr(service, "persist", original)
    assert service.run(db, p, PDF, a, server.adapter())["replay"]
    assert server.posts == 1 and server.searches == 1


@pytest.mark.integration
def test_content_conflict_and_owner_change_block_recreation(db):  # noqa: F811
    p, a = inputs()
    server = Server()
    server.corrupt = True
    with pytest.raises(CommunicationError):
        service.run(db, p, PDF, a, server.adapter())
    with pytest.raises(CommunicationError):
        service.run(db, p, PDF, a, server.adapter())
    assert server.posts == 1
    with db.begin() as s:
        s.scalar(select(Outreach)).owner = "bear"
    with pytest.raises(CommunicationError, match="owner_mismatch"):
        service.run(db, p, PDF, a, server.adapter())
    assert server.posts == 1


@pytest.mark.integration
def test_concurrent_workers_create_at_most_one_draft(db):  # noqa: F811
    p, a = inputs()
    server = Server()

    def worker(_):
        try:
            return service.run(db, p, PDF, a, server.adapter())
        except CommunicationError:
            return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(worker, range(5)))
    assert server.posts == 1 and any(results)
    assert service.run(db, p, PDF, a, server.adapter())["replay"]


@pytest.mark.parametrize("change", [{"granted_scopes": []}, {"valid": False}])
def test_draft_permission_lost_before_write(change):
    with httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail("Unexpected POST"))) as c:
        cred = credentials()
        adapter = gmail.DraftOnlyGmail(c, cred)
        for name, value in change.items():
            setattr(cred, name, value)
        with pytest.raises(GoogleReadError, match="exact_compose_scope"):
            adapter._request("POST", "/drafts", body={"message": {"raw": "synthetic"}})
        assert adapter.create_requests == 0
