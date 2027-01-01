"""Synthetic provider responses only; PostgreSQL tests use the disposable test database."""

import base64
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from alembic import command
from alembic.config import Config
from app.integrations import gmail_controlled_send as gmail
from app.integrations.gmail_controlled_send import (
    ControlledGmail,
    ReadAcceptanceApproval,
    load_capability,
    verify_sent,
)
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_domain import (
    Asset,
    Baseline,
    LegacyAttempt,
    MessagePackage,
    SendApproval,
    mime,
    sha,
)
from app.outreach.execution_models import Audit, Control, Legacy, Operation
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

NOW = datetime(2026, 12, 3, 4, 0, tzinfo=UTC)
ACCOUNT = "candidate@careerpilot.invalid"
CUTOVER = "a" * 64


def package(**changes):
    return MessagePackage(
        **{
            "account": ACCOUNT,
            "recipient": "jobs@company.invalid",
            "company_domain": "company.invalid",
            "subject": "Synthetic internship inquiry",
            "body": "Hello team,\n\nThis is synthetic test content.",
            "source_review_hash": "b" * 64,
            **changes,
        }
    )


def baseline(**changes):
    return Baseline(
        **{
            "account": ACCOUNT,
            "day": "2026-12-03",
            "unenumerated_upper_bound": 0,
            "exclusive_execution_verified": True,
            "coverage_evidence": "c" * 64,
            "containment_evidence": "d" * 64,
            "captured_at": NOW - timedelta(minutes=1),
            "expires_at": NOW + timedelta(minutes=20),
            **changes,
        }
    )


def approval(p=None, b=None, **changes):
    p, b = p or package(), b or baseline()
    op = changes.get("operation_id", "synthetic-inquiry")
    return SendApproval(
        **{
            "action": "send_one_controlled_outreach",
            "approved": True,
            "owner": "careerpilot",
            "account": p.account,
            "operation_id": op,
            "campaign_id": "synthetic",
            "package_sha256": p.fingerprint(),
            "raw_sha256": sha(mime(p, op)),
            "baseline_sha256": b.fingerprint(),
            "contact_clearance_sha256": "e" * 64,
            "cutover_approval_sha256": CUTOVER,
            "starts_at": NOW - timedelta(seconds=1),
            "expires_at": NOW + timedelta(minutes=15),
            **changes,
        }
    )


def credential(capability):
    return SimpleNamespace(
        valid=True,
        token="synthetic-token",
        granted_scopes=None,
        scopes=[
            "https://www.googleapis.com/auth/gmail."
            + ("compose" if capability == "compose" else "readonly")
        ],
    )


class Provider:
    def __init__(self, failure=None):
        self.failure, self.calls, self.sent_raw = failure, [], None
        self.client = httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request):
        self.calls.append((request.method, request.url.path))
        if request.method == "POST":
            assert request.url.path.endswith("/messages/send")
            self.sent_raw = json.loads(request.content)["raw"]
            if self.failure == "network":
                raise httpx.ReadTimeout("synthetic connection lost")
            if self.failure == "crash":
                raise KeyboardInterrupt("synthetic process interruption")
            if self.failure == "oauth":
                return httpx.Response(401, json={"error": "synthetic"})
            return httpx.Response(
                200, json={"id": "synthetic-message", "threadId": "synthetic-thread"}
            )
        if self.failure == "readback":
            return httpx.Response(503)
        assert request.method == "GET"
        return httpx.Response(200, json=self.resource())

    def resource(self):
        return {
            "id": "synthetic-message",
            "threadId": "synthetic-thread",
            "labelIds": ["SENT"],
            "raw": self.sent_raw,
        }

    def adapter(self, fail_preflight=False):
        def load(approval, capability):
            if fail_preflight:
                raise ValueError("synthetic OAuth failure")
            return credential(capability)

        return ControlledGmail(self.client, load, clock=lambda: NOW)

    def post_count(self):
        return sum(m == "POST" for m, _ in self.calls)


@pytest.fixture
def db(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL absent")
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    assert engine.url.database == "careerpilot_test"
    monkeypatch.setenv("OUTREACH_DATABASE_URL", url)
    command.upgrade(Config("outreach_alembic.ini"), "head")
    with engine.begin() as c:
        c.execute(
            text(
                "TRUNCATE outreach_execution.audit, outreach_execution.operation, "
                "outreach_execution.legacy, outreach_execution.control"
            )
        )
    yield sessionmaker(engine)
    engine.dispose()


def setup(db, b=None, p=None, a=None, reserve=True):
    b, p = b or baseline(), p or package()
    a = a or approval(p, b)
    with db.begin() as s:
        ledger.baseline(s, b, NOW)
        ledger.set_stop(s, ACCOUNT, False, expected_epoch=0, approval_hash=CUTOVER, now=NOW)
        if reserve:
            ledger.reserve(s, p, a, NOW)
    return p, a


@pytest.mark.parametrize(
    "changes",
    [
        {"owner": "bear"},
        {"action": "create_one_reviewed_gmail_draft"},
        {"approved": False},
        {"max_sends": 2},
        {"raw_sha256": "x" * 64},
    ],
)
def test_approval_rejects_wrong_authority(changes):
    with pytest.raises(ValidationError):
        approval(**changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"subject": "bad\r\nBcc: secret@other.invalid"},
        {"recipient": "a@company.invalid,b@company.invalid"},
        {"cc": ["a@company.invalid"]},
        {"bcc": ["a@company.invalid"]},
        {"recipient": "other@different.invalid"},
        {"body": "bad\rbody"},
    ],
)
def test_package_header_injection_rejected(changes):
    with pytest.raises(ValidationError):
        package(**changes)


def test_attachment_integrity_and_deferred_draft_path():
    content = b"%PDF-synthetic-only"
    p = package(
        mode="existing_draft",
        draft_id="synthetic-draft",
        attachments=[Asset(filename="Synthetic.pdf", sha256=sha(content), size_bytes=len(content))],
    )
    raw = mime(p, "synthetic-inquiry", {"Synthetic.pdf": content})
    with pytest.raises(CommunicationError, match="attachment_integrity"):
        mime(p, "synthetic-inquiry", {"Synthetic.pdf": b"%PDF-bad"})
    a = approval().model_copy(update={"package_sha256": p.fingerprint(), "raw_sha256": sha(raw)})
    with pytest.raises(CommunicationError, match="deferred"):
        a.bind(p, raw, NOW)


@pytest.mark.parametrize(
    "changes",
    [
        {"subject": "Different"},
        {"body": "Different"},
        {"recipient": "other@company.invalid"},
        {"account": "other@careerpilot.invalid"},
    ],
)
def test_exact_binding(changes):
    p = package(**changes)
    with pytest.raises(CommunicationError, match="exact_package"):
        approval().bind(p, mime(p, "synthetic-inquiry"), NOW)


@pytest.mark.parametrize(
    "expiry,start",
    [
        (NOW, NOW - timedelta(minutes=1)),
        (NOW + timedelta(hours=1), NOW),
        (NOW + timedelta(minutes=2), NOW + timedelta(seconds=1)),
    ],
)
def test_time_authority(expiry, start):
    with pytest.raises(CommunicationError):
        approval(expires_at=expiry, starts_at=start).check(NOW)


@pytest.mark.parametrize(
    "path,method",
    [
        ("/drafts", "POST"),
        ("/drafts/send", "POST"),
        ("/messages", "GET"),
        ("/messages/x/modify", "POST"),
        ("/messages/x", "DELETE"),
    ],
)
def test_transport_endpoint_allowlist(path, method):
    provider = Provider()
    with pytest.raises(CommunicationError, match="endpoint_rejected"):
        provider.adapter()._json(method, path, credential("compose"))
    assert provider.calls == []


def test_one_http_attempt_even_after_timeout():
    p, a, provider = package(), approval(), Provider("network")
    raw = mime(p, a.operation_id)
    adapter = provider.adapter()
    adapter.prepare(a, p, raw)
    with pytest.raises(ValueError):
        adapter.send(a, p, raw)
    with pytest.raises(CommunicationError, match="one_http"):
        adapter.send(a, p, raw)
    assert provider.post_count() == 1


@pytest.mark.parametrize("mutation", ["to", "body", "attachment", "label", "id", "operation"])
def test_acceptance_readback_must_match(mutation):
    p, provider = package(), Provider()
    raw = mime(p, "synthetic-inquiry")
    if mutation == "to":
        raw = raw.replace(b"jobs@company.invalid", b"else@company.invalid")
    elif mutation == "body":
        raw = mime(package(body="Different"), "synthetic-inquiry")
    elif mutation == "operation":
        raw = mime(p, "different")
    elif mutation == "attachment":
        raw = raw.replace(b"text/plain", b"application/pdf")
    provider.sent_raw = base64.urlsafe_b64encode(raw).decode()
    resource = provider.resource()
    if mutation == "label":
        resource["labelIds"] = ["DRAFT"]
    if mutation == "id":
        resource["id"] = "different"
    with pytest.raises(ValueError, match="readback"):
        verify_sent(resource, p, "synthetic-inquiry", "synthetic-message")


def test_success_replay_delivery_retry_does_not_spend_again(db):
    p, a = setup(db)
    provider = Provider()
    first = ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW)
    assert first["status"] == "accepted"
    assert ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW) == first
    with db.begin() as s:
        assert ledger.reserve(s, p, a, NOW)["status"] == "accepted"
        ledger.delivery(s, a.operation_id, "delayed", "f" * 64, NOW)
        ledger.delivery(s, a.operation_id, "delayed", "f" * 64, NOW)
        assert ledger.usage(s, ACCOUNT, "2026-12-03") == 1
        assert ledger.usage(s, ACCOUNT, "2026-12-04") == 0
    assert provider.post_count() == 1


def test_concurrent_dispatch_one_http(db):
    _, a = setup(db)
    provider = Provider()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: ledger.dispatch(
                    db, a.operation_id, provider.adapter(), clock=lambda: NOW
                ),
                range(2),
            )
        )
    assert provider.post_count() == 1
    assert all(r["status"] in {"dispatching", "accepted"} for r in results)


def test_concurrent_reservation_and_conflicting_new_identity(db):
    p, a = setup(db, reserve=False)

    def run(_):
        with db.begin() as s:
            return ledger.reserve(s, p, a, NOW)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert len(list(pool.map(run, range(2)))) == 2
    with db() as s:
        assert s.scalar(select(func.count()).select_from(Operation)) == 1
    with pytest.raises(CommunicationError), db.begin() as s:
        ledger.reserve(s, p, approval(operation_id="different"), NOW)


@pytest.mark.parametrize(
    "bad",
    [
        {"unenumerated_upper_bound": None},
        {"exclusive_execution_verified": False},
        {"expires_at": NOW},
    ],
)
def test_unknown_or_expired_baseline_cannot_arm(db, bad):
    with db.begin() as s:
        ledger.baseline(s, baseline(**bad), NOW)
    with pytest.raises(CommunicationError), db.begin() as s:
        ledger.set_stop(s, ACCOUNT, False, expected_epoch=0, approval_hash=CUTOVER, now=NOW)


def test_known_upper_bound_exhausts_capacity(db):
    b = baseline(unenumerated_upper_bound=10)
    p, a = setup(db, b=b, reserve=False)
    with pytest.raises(CommunicationError, match="capacity_exhausted"), db.begin() as s:
        ledger.reserve(s, p, a, NOW)


@pytest.mark.parametrize("failure", ["network", "oauth", "readback"])
def test_uncertain_never_retries(db, failure):
    _, a = setup(db)
    provider = Provider(failure)
    assert (
        ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW)["status"]
        == "uncertain"
    )
    assert (
        ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW)["status"]
        == "uncertain"
    )
    with db() as s:
        assert ledger.usage(s, ACCOUNT, "2026-12-04") == 1
    assert provider.post_count() == 1


def test_oauth_preflight_failure_does_not_begin(db):
    _, a = setup(db)
    provider = Provider()
    with pytest.raises(ValueError):
        ledger.dispatch(db, a.operation_id, provider.adapter(True), clock=lambda: NOW)
    with db() as s:
        assert ledger.status(s, a.operation_id)["status"] == "reserved"
    assert provider.post_count() == 0


@pytest.mark.parametrize("gate", ["stop", "optout", "expired", "lease", "epoch"])
def test_pre_dispatch_gates(db, gate):
    _, a = setup(db)
    if gate in {"stop", "epoch"}:
        with db.begin() as s:
            epoch = ledger.set_stop(s, ACCOUNT, now=NOW)
            if gate == "epoch":
                ledger.set_stop(
                    s, ACCOUNT, False, expected_epoch=epoch, approval_hash=CUTOVER, now=NOW
                )
    if gate == "optout":
        with db.begin() as s:
            ledger.opt_out(s, ACCOUNT, package().recipient, NOW)
    now = (
        NOW + timedelta(minutes=16 if gate == "expired" else 11)
        if gate in {"expired", "lease"}
        else NOW
    )
    provider = Provider()
    with pytest.raises(CommunicationError):
        ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: now)
    assert provider.post_count() == 0


def read_approval():
    return ReadAcceptanceApproval(
        action="reconcile_exact_outreach_acceptance",
        approved=True,
        account=ACCOUNT,
        operation_id="synthetic-inquiry",
        package_sha256=package().fingerprint(),
        message_id="synthetic-message",
        starts_at=NOW,
        expires_at=NOW + timedelta(minutes=5),
    )


def test_lost_ack_manual_exact_reconciliation(db):
    _, a = setup(db)
    provider = Provider("network")  # Server has synthetic bytes despite missing response.
    ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW)
    provider.failure = None
    result = ledger.reconcile(
        db, a.operation_id, provider.adapter(), read_approval(), clock=lambda: NOW
    )
    assert result["status"] == "accepted"
    assert (
        ledger.reconcile(db, a.operation_id, provider.adapter(), read_approval(), clock=lambda: NOW)
        == result
    )
    assert provider.post_count() == 1


def test_interruption_after_intent_requires_recovery(db):
    _, a = setup(db)
    provider = Provider("crash")
    with pytest.raises(KeyboardInterrupt):
        ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW)
    with db() as s:
        assert ledger.status(s, a.operation_id)["status"] == "dispatching"
    with db.begin() as s:
        ledger.recover(s, ACCOUNT, NOW)
    assert (
        ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW)["status"]
        == "uncertain"
    )
    with db() as s:
        assert s.get(Control, ledger.account_key(ACCOUNT)).stopped
    assert provider.post_count() == 1


def test_actual_process_exit_and_new_process_recovery(db, tmp_path):
    setup(db)
    env = {**os.environ, "PYTHONPATH": str(Path("backend").resolve())}
    marker = tmp_path / "synthetic_provider_acceptance.txt"
    code = """import os
from datetime import datetime,UTC
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.outreach.execution_ledger import dispatch
class Synthetic:
 def prepare(self,*args): pass
 def send(self,*args):
  Path(os.environ['SYNTHETIC_MARKER']).write_text('synthetic accepted, not a real email')
  os._exit(17)
s=sessionmaker(create_engine(os.environ['TEST_DATABASE_URL'],hide_parameters=True))
dispatch(s,'synthetic-inquiry',Synthetic(),clock=lambda:datetime(2026,12,3,4,tzinfo=UTC))
"""
    env["SYNTHETIC_MARKER"] = str(marker)
    assert (
        subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, timeout=20
        ).returncode
        == 17
    )
    assert marker.exists()
    recovery = """import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.outreach.execution_ledger import recover
s=sessionmaker(create_engine(os.environ['TEST_DATABASE_URL'],hide_parameters=True))
with s.begin() as db: recover(db,'candidate@careerpilot.invalid')
"""
    assert (
        subprocess.run(
            [sys.executable, "-c", recovery], env=env, capture_output=True, timeout=20
        ).returncode
        == 0
    )
    with db() as s:
        assert ledger.status(s, "synthetic-inquiry")["status"] == "uncertain"
        assert ledger.usage(s, ACCOUNT, "2026-12-04") == 1


def test_legacy_identity_replay_and_no_zeroing(db):
    with db.begin() as s:
        ledger.baseline(s, baseline(unenumerated_upper_bound=None), NOW)
        attempt = LegacyAttempt(
            identity="old",
            account=ACCOUNT,
            recipient="prior@prior.invalid",
            company_domain="prior.invalid",
            state="pending",
            original_day="2026-11-30",
            evidence_sha256="f" * 64,
        )
        ledger.import_legacy(s, attempt, now=NOW)
        ledger.import_legacy(s, attempt, now=NOW)
        assert ledger.usage(s, ACCOUNT, "2026-12-03") == 1
        accepted = attempt.model_copy(
            update={
                "state": "accepted",
                "accepted_day": "2026-11-30",
                "message_id": "synthetic-old",
                "delivery": "delayed",
            }
        )
        ledger.import_legacy(s, accepted, manual_resolution=True, now=NOW)
        assert ledger.usage(s, ACCOUNT, "2026-12-03") == 0
        assert (
            s.get(Control, ledger.account_key(ACCOUNT)).data["baseline"]["unenumerated_upper_bound"]
            is None
        )
        assert s.scalar(select(func.count()).select_from(Legacy)) == 1


def test_transaction_rollback_does_not_reserve(db):
    p, a = setup(db, reserve=False)
    with pytest.raises(RuntimeError), db.begin() as s:
        ledger.reserve(s, p, a, NOW)
        raise RuntimeError("synthetic rollback")
    with db() as s:
        assert s.scalar(select(func.count()).select_from(Operation)) == 0
        assert ledger.usage(s, ACCOUNT, "2026-12-03") == 0


def test_dry_run_cli_needs_no_database_or_credentials(tmp_path):
    # CLI only accepts files in repository-private storage.
    folder = Path("private/test_outreach_cli")
    folder.mkdir(exist_ok=True)
    request, output = folder / "request.json", folder / "output.json"
    request.write_text(
        json.dumps({"package": package().model_dump(mode="json"), "operation_id": "synthetic"})
    )
    env = {
        k: v for k, v in os.environ.items() if k not in {"OUTREACH_DATABASE_URL", "DATABASE_URL"}
    }
    result = subprocess.run(
        [
            sys.executable,
            "scripts/controlled_outreach.py",
            "execute",
            "--request",
            str(request),
            "--output",
            str(output),
        ],
        env=env,
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 0
    assert json.loads(output.read_text())["provider_access"] is False


def test_production_database_guard():
    engine = create_engine("postgresql+psycopg://test:test@localhost/careerpilot")
    with sessionmaker(engine)() as s, pytest.raises(CommunicationError, match="dedicated"):
        ledger.isolated(s)
    engine.dispose()


@pytest.mark.parametrize("failure", [None, "refresh", "scope", "account", "client", "expiry"])
def test_existing_oauth_capability_refresh_and_binding(monkeypatch, failure):
    cred = MagicMock(
        client_id="synthetic-client",
        token_uri="https://oauth2.googleapis.com/token",
        scopes=gmail.gmail_compose_consent.SCOPES,
        granted_scopes=None,
        valid=False,
        token="synthetic",
        refresh_token="synthetic-refresh",
    )

    def refresh(_):
        if failure == "refresh":
            raise ValueError("synthetic refresh rejection")
        cred.valid = True

    cred.refresh.side_effect = refresh
    cred.to_json.return_value = "{}"
    if failure == "scope":
        cred.scopes = ["https://mail.google.com/"]
    if failure == "client":
        cred.client_id = "different"
    vault = MagicMock()
    vault.get_password.return_value = "{}"
    monkeypatch.setattr(gmail, "secure_vault", lambda: vault)
    monkeypatch.setattr(
        gmail, "client_config", lambda _: {"installed": {"client_id": "synthetic-client"}}
    )
    monkeypatch.setattr(gmail.Credentials, "from_authorized_user_info", lambda _: cred)
    calls = []

    def handler(request):
        calls.append(request.url.path)
        assert request.method == "GET" and request.url.path.endswith("/profile")
        return httpx.Response(
            200,
            json={"emailAddress": "wrong@careerpilot.invalid" if failure == "account" else ACCOUNT},
        )

    a = approval(expires_at=NOW) if failure == "expiry" else approval()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        if failure:
            with pytest.raises((ValueError, CommunicationError)):
                load_capability("synthetic-client.json", a, client, "compose", clock=lambda: NOW)
            vault.set_password.assert_not_called()
        else:
            assert (
                load_capability("synthetic-client.json", a, client, "compose", clock=lambda: NOW)
                is cred
            )
            assert len(calls) == 1
            vault.set_password.assert_called_once()
    if failure == "expiry":
        vault.get_password.assert_not_called()


def test_stop_during_preflight_cannot_send(db):
    _, a = setup(db)
    provider = Provider()
    adapter = provider.adapter()
    original = adapter.prepare

    def preflight(*args):
        original(*args)
        with db.begin() as s:
            ledger.set_stop(s, ACCOUNT, now=NOW)

    adapter.prepare = preflight
    with pytest.raises(CommunicationError, match="stop"):
        ledger.dispatch(db, a.operation_id, adapter, clock=lambda: NOW)
    assert provider.post_count() == 0


def test_stop_while_http_inflight_does_not_claim_cancellation(db):
    _, a = setup(db)
    provider = Provider()
    adapter = provider.adapter()
    original = adapter.send

    def send(*args):
        with db.begin() as s:
            ledger.set_stop(s, ACCOUNT, now=NOW)
        return original(*args)

    adapter.send = send
    assert ledger.dispatch(db, a.operation_id, adapter, clock=lambda: NOW)["status"] == "accepted"
    with db() as s:
        assert s.get(Control, ledger.account_key(ACCOUNT)).stopped
    assert provider.post_count() == 1


def test_accepted_provider_then_local_commit_failure(db, monkeypatch):
    _, a = setup(db)
    provider = Provider()
    original = ledger.event

    def fail(s, account, kind, *args, **kwargs):
        if kind == "gmail_acceptance_verified":
            raise RuntimeError("synthetic local commit failure")
        return original(s, account, kind, *args, **kwargs)

    monkeypatch.setattr(ledger, "event", fail)
    with pytest.raises(RuntimeError):
        ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW)
    with db.begin() as s:
        assert ledger.status(s, a.operation_id)["status"] == "dispatching"
        ledger.recover(s, ACCOUNT, NOW)
    monkeypatch.setattr(ledger, "event", original)
    assert (
        ledger.reconcile(
            db, a.operation_id, provider.adapter(), read_approval(), clock=lambda: NOW
        )["status"]
        == "accepted"
    )
    assert provider.post_count() == 1


def test_mutation_during_preflight_rejected(db):
    _, a = setup(db)
    provider = Provider()
    adapter = provider.adapter()
    original = adapter.prepare

    def prepare(*args):
        original(*args)
        with db.begin() as s:
            row = s.get(Operation, a.operation_id)
            row.data = {**row.data, "package": package(body="tampered").model_dump(mode="json")}

    adapter.prepare = prepare
    with pytest.raises(CommunicationError, match="persisted_binding_changed"):
        ledger.dispatch(db, a.operation_id, adapter, clock=lambda: NOW)
    assert provider.post_count() == 0


def test_wrong_manual_reconciliation_hash_never_reads(db):
    _, a = setup(db)
    provider = Provider("network")
    ledger.dispatch(db, a.operation_id, provider.adapter(), clock=lambda: NOW)
    before = len(provider.calls)
    grant = read_approval().model_copy(update={"package_sha256": "0" * 64})
    with pytest.raises(CommunicationError):
        ledger.reconcile(db, a.operation_id, provider.adapter(), grant, clock=lambda: NOW)
    assert len(provider.calls) == before


def test_legacy_duplicate_blocks_target(db):
    with db.begin() as s:
        ledger.baseline(s, baseline(), NOW)
        ledger.import_legacy(
            s,
            LegacyAttempt(
                identity="legacy-target",
                account=ACCOUNT,
                recipient=package().recipient,
                company_domain=package().company_domain,
                state="uncertain",
                original_day="2026-12-01",
                evidence_sha256="f" * 64,
            ),
            now=NOW,
        )
        ledger.set_stop(s, ACCOUNT, False, expected_epoch=0, approval_hash=CUTOVER, now=NOW)
    with pytest.raises(CommunicationError, match="legacy_contact_conflict"), db.begin() as s:
        ledger.reserve(s, package(), approval(), NOW)


def test_replay_changed_approval_conflicts(db):
    p, a = setup(db)
    with pytest.raises(CommunicationError, match="replay_conflict"), db.begin() as s:
        ledger.reserve(s, p, a.model_copy(update={"contact_clearance_sha256": "0" * 64}), NOW)


def test_weekend_and_midnight_block_sending():
    saturday = datetime(2026, 12, 5, 4, tzinfo=UTC)
    with pytest.raises(CommunicationError, match="weekday"):
        approval(starts_at=saturday, expires_at=saturday + timedelta(minutes=10)).check(saturday)
    midnight = datetime(2026, 12, 3, 18, 30, tzinfo=UTC)
    with pytest.raises(CommunicationError, match="day_expired"):
        approval(
            starts_at=midnight - timedelta(minutes=1), expires_at=midnight + timedelta(minutes=1)
        ).check(midnight)


@pytest.mark.parametrize("reason", ["existing_draft", "prior_contact", "candidate_fee"])
def test_contact_hold_blocks_company_without_inventing_send_or_reservation(db, reason):
    with db.begin() as s:
        ledger.baseline(s, baseline(), NOW)
        ledger.contact_hold(
            s, ACCOUNT, "company.invalid", "jobs@company.invalid", reason, "a" * 64, NOW
        )
        ledger.contact_hold(
            s, ACCOUNT, "company.invalid", "jobs@company.invalid", reason, "a" * 64, NOW
        )
        assert ledger.usage(s, ACCOUNT, "2026-12-03") == 0
        assert len(ledger.control(s, ACCOUNT).data["contact_holds"]) == 1
        ledger.set_stop(s, ACCOUNT, False, expected_epoch=0, approval_hash=CUTOVER, now=NOW)
    p = package(recipient="different-employee@company.invalid")
    with pytest.raises(CommunicationError, match="contact_on_hold"), db.begin() as s:
        ledger.reserve(s, p, approval(p), NOW)
    with db() as s:
        assert s.scalar(select(func.count()).select_from(Operation)) == 0


def test_contact_hold_requires_stopped_control(db):
    setup(db, reserve=False)
    with pytest.raises(CommunicationError, match="stop_before_contact"), db.begin() as s:
        ledger.contact_hold(
            s, ACCOUNT, "company.invalid", "jobs@company.invalid", "existing_draft", "a" * 64, NOW
        )


def seed_accepted_legacy(db):
    with db.begin() as s:
        ledger.baseline(s, baseline(unenumerated_upper_bound=None), NOW)
        return ledger.import_legacy(
            s,
            LegacyAttempt(
                identity="original-send",
                account=ACCOUNT,
                recipient="jobs@company.invalid",
                company_domain="company.invalid",
                state="accepted",
                original_day="2026-12-01",
                accepted_day="2026-12-01",
                message_id="provider-original",
                evidence_sha256="e" * 64,
                delivery="delayed",
            ),
            now=NOW,
        )


def test_legacy_bounce_preserves_acceptance_capacity_stop_and_replay(db):
    key = seed_accepted_legacy(db)
    with db.begin() as s:
        ledger.legacy_delivery(s, ACCOUNT, "original-send", "bounced", "f" * 64, NOW)
    with db() as s:
        count = s.scalar(select(func.count()).select_from(Audit))
    with db.begin() as s:
        ledger.legacy_delivery(s, ACCOUNT, "original-send", "bounced", "f" * 64, NOW)
        row = s.get(Legacy, key)
        assert row.data["state"] == "accepted" and row.data["message_id"] == "provider-original"
        assert row.data["delivery"] == "bounced"
        assert row.data["evidence_sha256"] == "e" * 64
        assert ledger.usage(s, ACCOUNT, "2026-12-01") == 1
        assert ledger.usage(s, ACCOUNT, "2026-12-03") == 0
        assert ledger.control(s, ACCOUNT).stopped
        assert ledger.control(s, ACCOUNT).data["baseline"]["unenumerated_upper_bound"] is None
        assert s.scalar(select(func.count()).select_from(Audit)) == count
        assert s.scalar(select(func.count()).select_from(Operation)) == 0


@pytest.mark.parametrize(
    "state,proof", [("unknown", "a" * 64), ("bounced", "x" * 64), ("bounced", "a")]
)
def test_legacy_delivery_invalid_evidence_or_state(db, state, proof):
    seed_accepted_legacy(db)
    with pytest.raises(CommunicationError), db.begin() as s:
        ledger.legacy_delivery(s, ACCOUNT, "original-send", state, proof, NOW)


def test_legacy_delivery_cannot_change_other_account_or_reopen_failure(db):
    seed_accepted_legacy(db)
    with pytest.raises(CommunicationError), db.begin() as s:
        ledger.legacy_delivery(
            s, "other@careerpilot.invalid", "original-send", "bounced", "f" * 64, NOW
        )
    with db.begin() as s:
        ledger.legacy_delivery(s, ACCOUNT, "original-send", "bounced", "f" * 64, NOW)
    with pytest.raises(CommunicationError, match="terminal_conflict"), db.begin() as s:
        ledger.legacy_delivery(s, ACCOUNT, "original-send", "delayed", "a" * 64, NOW)


def test_original_acceptance_import_replay_preserves_newer_bounce(db):
    key = seed_accepted_legacy(db)
    with db() as s:
        original = LegacyAttempt.model_validate(s.get(Legacy, key).data)
    with db.begin() as s:
        ledger.legacy_delivery(s, ACCOUNT, "original-send", "bounced", "f" * 64, NOW)
    with db() as s:
        count = s.scalar(select(func.count()).select_from(Audit))
    with db.begin() as s:
        assert ledger.import_legacy(s, original, now=NOW) == key
        assert s.get(Legacy, key).data["delivery"] == "bounced"
        assert ledger.usage(s, ACCOUNT, "2026-12-01") == 1
        assert s.scalar(select(func.count()).select_from(Audit)) == count


@pytest.mark.parametrize("capability", ["compose", "readonly"])
def test_scope_change_after_preflight_denies_send(capability):
    message, grant, provider = package(), approval(), Provider()
    raw = mime(message, grant.operation_id)
    adapter = provider.adapter()
    adapter.prepare(grant, message, raw)
    getattr(adapter, capability).granted_scopes = []
    with pytest.raises(CommunicationError, match="scope_mismatch"):
        adapter.send(grant, message, raw)
    assert provider.calls == [] and adapter.send_requests == 0


def test_explicit_empty_grant_cannot_read_back():
    provider = Provider()
    readonly = credential("readonly")
    readonly.granted_scopes = []
    with pytest.raises(CommunicationError, match="scope_mismatch"):
        provider.adapter()._get("abc", readonly)
    assert provider.calls == []
