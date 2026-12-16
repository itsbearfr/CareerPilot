"""Synthetic human relay against PostgreSQL; no claims of real Bear actions."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command as migrate
from alembic.config import Config
from app.applications.domain import digest
from app.pilot.handoff import CHECKS, Package, PilotError, command, snapshot
from app.pilot.models import PilotEvent
from sqlalchemy import func, select, text
from test_outreach_postgres import db  # noqa: F401

pytestmark = pytest.mark.integration
ASSET = b"%PDF-1.7 synthetic integrity fixture; not a real resume"
H = "a" * 64


@pytest.fixture
def pilot(db, monkeypatch):  # noqa: F811
    engine = db.kw["bind"]
    monkeypatch.setenv("PILOT_DATABASE_URL", engine.url.render_as_string(hide_password=False))
    migrate.upgrade(Config("pilot_alembic.ini"), "head")
    with db.begin() as s:
        s.execute(
            text("TRUNCATE pilot.first_application_pilot_events, pilot.first_application_pilot")
        )
    return Pilot(db)


class Pilot:
    def __init__(self, sessions):
        self.sessions = sessions
        self.now = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)
        self.version = 0
        self.package = dict(
            version=1,
            candidate_key=H,
            company="Synthetic employer",
            job_key="synthetic:ai:1",
            title="Synthetic AI intern",
            application_url="https://employer.invalid/ai",
            resume_filename="synthetic.pdf",
            resume_sha256=hashlib.sha256(ASSET).hexdigest(),
            resume_size=len(ASSET),
            source_sha256=H,
            source_checked_at=self.now.isoformat(),
            history_snapshot_sha256=H,
            checks={
                k: dict(status="pass", evidence_sha256=H, explanation="Synthetic checked")
                for k in CHECKS
            },
            answers=[
                dict(
                    field="name",
                    value="Synthetic Candidate",
                    required=True,
                    confirmed=True,
                    evidence_sha256=H,
                )
            ],
        )

    def do(self, action, payload=None, **kw):
        with self.sessions.begin() as s:
            result = command(
                s,
                kw.pop("event_id", uuid4().hex),
                kw.pop("version", self.version),
                action,
                payload or {},
                kw.pop("now", self.now),
                asset=kw.pop("asset", ASSET),
            )
        self.version = result["version"]
        return result

    def prepare(self):
        return self.do("prepare", self.package)

    def approval(self):
        return dict(
            package_sha256=digest(Package.model_validate(self.package).model_dump(mode="json")),
            user_approval_sha256=H,
            history_clearance_sha256=H,
            overlap_pause_sha256=H,
            approved_by_user=True,
            no_prior_or_inflight_application=True,
            overlapping_submissions_paused=True,
            human_attended=True,
            issued_at=self.now.isoformat(),
            expires_at=(self.now + timedelta(minutes=30)).isoformat(),
            history_checked_at=self.now.isoformat(),
            other_confirmed_today=0,
            other_pending=0,
            other_uncertain=0,
        )

    def approved(self):
        self.prepare()
        return self.do("approve", self.approval())

    def binding(self):
        return dict(package_sha256=self.approval()["package_sha256"], owner="bear")

    def processing(self):
        self.approved()
        claim = self.do("claim", self.binding())
        self.do(
            "begin",
            {**self.binding(), "attempt_id": claim["attempt_id"], "human_witness_sha256": H},
        )
        return dict(
            attempt_id=claim["attempt_id"],
            **self.binding(),
            outcome="submitted",
            occurred_at=self.now.isoformat(),
            human_witness_sha256=H,
            employer_evidence_sha256=H,
            employer_confirmation_id="synthetic-confirmation",
        )


def test_success_and_replay_one_reservation(pilot):
    result = pilot.processing()
    version = pilot.version
    first = pilot.do("result", result, event_id="same")
    replay = pilot.do("result", result, event_id="same", version=version)
    assert first["status"] == "submitted" and first["reservation"] == "confirmed"
    assert replay["replayed"] and replay["version"] == first["version"]
    with pilot.sessions() as s:
        assert s.scalar(select(func.count()).select_from(PilotEvent)) == 5
    with pytest.raises(PilotError):
        pilot.do("claim", pilot.binding())


@pytest.mark.parametrize("check", sorted(CHECKS))
def test_each_unresolved_mandatory_check_blocks(pilot, check):
    pilot.package["checks"][check]["status"] = "unknown"
    pilot.prepare()
    with pytest.raises(PilotError, match="readiness"):
        pilot.do("approve", pilot.approval())


@pytest.mark.parametrize(
    "change", ["package", "expiry", "history", "capacity", "pending", "uncertain"]
)
def test_approval_fail_closed(pilot, change):
    pilot.prepare()
    approval = pilot.approval()
    if change == "package":
        approval["package_sha256"] = "b" * 64
    elif change == "expiry":
        approval["expires_at"] = pilot.now.isoformat()
    elif change == "history":
        approval["history_checked_at"] = (pilot.now - timedelta(minutes=11)).isoformat()
    else:
        approval[
            {
                "capacity": "other_confirmed_today",
                "pending": "other_pending",
                "uncertain": "other_uncertain",
            }[change]
        ] = 30
    with pytest.raises(PilotError):
        pilot.do("approve", approval)


def test_asset_changed_and_missing_answer(pilot):
    with pytest.raises(PilotError, match="asset"):
        pilot.do("prepare", pilot.package, asset=b"%PDF-changed")
    pilot.package["answers"][0]["confirmed"] = False
    pilot.prepare()
    with pytest.raises(PilotError, match="readiness"):
        pilot.do("approve", pilot.approval())


def test_concurrent_claims_single_winner(pilot):
    pilot.approved()
    version = pilot.version

    def claim(_):
        try:
            with pilot.sessions.begin() as s:
                return command(
                    s, uuid4().hex, version, "claim", pilot.binding(), pilot.now, asset=ASSET
                )["reservation"]
        except PilotError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(claim, range(4)))
    assert outcomes.count("pending") == 1 and outcomes.count("rejected") == 3


@pytest.mark.parametrize("action", ["stop", "expire"])
def test_uncertain_retains_capacity_no_retry_and_manual_reconcile(pilot, action):
    result = pilot.processing()
    if action == "expire":
        pilot.now += timedelta(minutes=11)
    stopped = pilot.do(action)
    assert stopped["status"] == stopped["reservation"] == "uncertain"
    with pytest.raises(PilotError):
        pilot.do("claim", pilot.binding())
    with pytest.raises(PilotError, match="manual_reconciliation"):
        pilot.do("result", result)
    resolved = pilot.do("reconcile", result)
    assert resolved["status"] == "submitted" and resolved["reservation"] == "confirmed"


@pytest.mark.parametrize(
    "field", ["attempt_id", "package_sha256", "owner", "employer_evidence_sha256"]
)
def test_manipulated_results_rejected(pilot, field):
    result = pilot.processing()
    result[field] = {
        "attempt_id": "other",
        "package_sha256": "b" * 64,
        "owner": "careerpilot",
        "employer_evidence_sha256": None,
    }[field]
    with pytest.raises(ValueError):
        pilot.do("result", result)


def test_event_collision_and_no_second_case(pilot):
    pilot.prepare()
    with pytest.raises(PilotError, match="already_exists"):
        pilot.do("prepare", pilot.package)
    pilot.do("stop", event_id="stop")
    with pytest.raises(PilotError, match="event_id_payload_conflict"):
        pilot.do("stop", {"changed": True}, event_id="stop", version=1)


def test_stop_before_claim_and_expired_authorization(pilot):
    pilot.approved()
    with pytest.raises(PilotError, match="expired"):
        pilot.do("claim", pilot.binding(), now=pilot.now + timedelta(minutes=31))
    pilot.do("stop")
    with pytest.raises(PilotError, match="approval"):
        pilot.do("claim", pilot.binding())


def test_transaction_rollback_and_recovery_new_session(pilot):
    with pytest.raises(RuntimeError):
        with pilot.sessions.begin() as s:
            command(s, "crash", 0, "prepare", pilot.package, pilot.now, asset=ASSET)
            raise RuntimeError("synthetic crash before commit")
    with pilot.sessions() as s:
        assert snapshot(s) is None
    pilot.prepare()
    # Original connection discarded; PostgreSQL retains the committed review.
    with pilot.sessions() as s:
        assert snapshot(s)["version"] == 1


def test_wrong_owner_or_changed_asset_cannot_claim(pilot):
    pilot.approved()
    with pytest.raises(PilotError, match="owner"):
        pilot.do("claim", {**pilot.binding(), "owner": "careerpilot"})
    with pytest.raises(PilotError, match="asset"):
        pilot.do("claim", pilot.binding(), asset=b"%PDF-altered")
    with pilot.sessions() as s:
        assert snapshot(s)["reservation"] == "none"


def test_begin_expired_lease_and_human_presence(pilot):
    pilot.approved()
    claim = pilot.do("claim", pilot.binding())
    begin = {**pilot.binding(), "attempt_id": claim["attempt_id"]}
    with pytest.raises(PilotError, match="human_attendance"):
        pilot.do("begin", begin)
    with pytest.raises(PilotError, match="claim_not_valid"):
        pilot.do(
            "begin", {**begin, "human_witness_sha256": H}, now=pilot.now + timedelta(minutes=11)
        )


def test_failed_result_releases_but_never_retries(pilot):
    result = pilot.processing()
    result["outcome"] = "not_submitted"
    response = pilot.do("result", result)
    assert response["reservation"] == "released"
    with pytest.raises(PilotError):
        pilot.do("claim", pilot.binding())


def test_dedicated_database_guard_without_connection():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    for name in ["careerpilot", "careerpilot_integration_sandbox", "careerpilot_gmail_review"]:
        engine = create_engine(f"postgresql+psycopg://unused@localhost/{name}")
        with Session(engine) as s, pytest.raises(PilotError, match="dedicated"):
            snapshot(s)  # rejected before connecting
        engine.dispose()


def test_atomic_approval_audit_rollback(pilot):
    pilot.prepare()
    with pytest.raises(RuntimeError):
        with pilot.sessions.begin() as s:
            command(s, "approve-crash", 1, "approve", pilot.approval(), pilot.now, asset=ASSET)
            raise RuntimeError("synthetic crash")
    with pilot.sessions() as s:
        assert snapshot(s)["status"] == "review"
        assert s.get(PilotEvent, "approve-crash") is None


def test_resume_and_field_changes_invalidate_approval_hash(pilot):
    before = pilot.approval()["package_sha256"]
    pilot.package["answers"][0]["value"] = "Another synthetic candidate"
    pilot.prepare()
    with pytest.raises(PilotError, match="approval_package"):
        pilot.do("approve", {**pilot.approval(), "package_sha256": before})


def test_optional_unconfirmed_information_must_not_leave(pilot):
    pilot.package["answers"].append(
        dict(
            field="optional_statement",
            value="Unconfirmed synthetic claim",
            required=False,
            confirmed=False,
            evidence_sha256=H,
        )
    )
    pilot.prepare()
    with pytest.raises(PilotError, match="readiness"):
        pilot.do("approve", pilot.approval())


def test_no_http_or_browser_side_effects(pilot, monkeypatch):
    import webbrowser

    import httpx

    def forbidden(*args, **kw):
        raise AssertionError("external transport forbidden")

    monkeypatch.setattr(httpx.Client, "request", forbidden)
    monkeypatch.setattr(webbrowser, "open", forbidden)
    pilot.do("result", pilot.processing())


def test_pilot_migration_is_separate_and_rejects_deployed_target(pilot, monkeypatch):
    with pilot.sessions() as s:
        assert s.scalar(text("SELECT version_num FROM public.alembic_version")) == "0005"
        assert s.scalar(text("SELECT version_num FROM pilot.pilot_alembic_version")) == "pilot_0001"
    monkeypatch.setenv("PILOT_DATABASE_URL", "postgresql+psycopg://unused@localhost/careerpilot")
    with pytest.raises(ValueError, match="dedicated"):
        migrate.upgrade(Config("pilot_alembic.ini"), "head")
