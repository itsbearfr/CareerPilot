"""Explicit synthetic PostgreSQL/real-Sheets trial; never calls Bear or an employer."""

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from app.applications.budgets import Limits, bind, configure, usage  # noqa: E402
from app.applications.domain import ApplicationError  # noqa: E402
from app.applications.fixtures import scenario  # noqa: E402
from app.applications.service import Command, create_application, execute, snapshot  # noqa: E402
from app.applications.sync import synchronize  # noqa: E402
from app.integrations.sheets_live_sandbox import LiveSandboxSheets  # noqa: E402
from app.integrations.sheets_oauth import load  # noqa: E402
from app.models import Application, BudgetReservation, QueueInbox, QueueOutbox  # noqa: E402
from phase3 import database  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

PRIVATE = ROOT / "private/phase4_5"


def main():
    approval = json.loads((PRIVATE / "sheets_authorization.json").read_text("utf-8"))
    if approval.get("create_one_synthetic_sandbox") is not True:
        raise ApplicationError("sandbox_authorization_required")
    if (PRIVATE / "sheet_trial_run.json").exists():
        raise ApplicationError("existing_trial_requires_review_before_replay")
    credentials = load(ROOT / "private/google-oauth-client.json")
    receipt = json.loads((PRIVATE / "sheet_creation.json").read_text("utf-8"))
    engine = database("careerpilot_integration_sandbox")
    sessions = sessionmaker(engine)
    run = "sandbox-" + uuid4().hex
    now = datetime.now(UTC)
    limits = Limits.model_validate_json(
        (ROOT / "config/careerpilot_campaign_limits.json").read_text()
    )
    with sessions.begin() as s:
        configure(s, run, limits, now=now)
    states = {}
    for name in ["confirmed", "uncertain", "failed", "wrong_owner", "awaiting_bear"]:
        data, preparation = scenario(now)
        data.candidate_ref = run
        data.campaign_ref = run
        data.job_key = "sandbox:" + name + ":" + run
        data.application_url = "https://employer.invalid/" + name + "/" + run
        preparation.bundle["candidate"]["candidate_ref"] = run
        preparation.bundle["campaign"]["campaign_id"] = run
        preparation.job.job_ref = data.job_key
        with sessions.begin() as s:
            bind(s, run, run)
            state = create_application(s, data, str(uuid4()), now)
        for action, kw in [
            ("transition", {"target": "evaluating"}),
            ("prepare", {"preparation": preparation}),
            ("approve", {}),
        ]:
            command = Command(
                event_id=str(uuid4()),
                expected_version=state["version"],
                action=action,
                actor="careerpilot" if action == "prepare" else "manual",
                package_hash=state.get("package_hash"),
                **kw,
            )
            with sessions.begin() as s:
                state = execute(s, state["application_id"], command, now)
        states[name] = state
    (PRIVATE / "sheet_trial_run.json").write_text(
        json.dumps(
            {
                "budget_id": run,
                "application_ids": {k: v["application_id"] for k, v in states.items()},
                "at": now.isoformat(),
                "synthetic_only": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("Synthetic applications approved locally; shared budget binding persisted.", flush=True)
    last = [0.0]

    def pace(_):
        time.sleep(max(0, 1.1 - (time.monotonic() - last[0])))
        last[0] = time.monotonic()

    with httpx.Client(trust_env=False, event_hooks={"request": [pace]}) as client:
        adapter = LiveSandboxSheets(
            client, credentials, receipt, [v["application_id"] for v in states.values()]
        )
        adapter.write_row(
            "Readme",
            2,
            [
                "SYNTHETIC INTEGRATION TEST ONLY. No real applications, email or tracker changes. "
                "PostgreSQL owns Queue. Consumers append Events and wait for committed claim ack. "
                "Budget values are proposed maximums, not authorization. "
                "Bear automations unchanged."
            ],
        )
        initial = synchronize(sessions, adapter)
        assert initial["pending"] == 0
        print("Initial real Sheets publication and readback passed.", flush=True)
        claims = {}
        for name in ["confirmed", "uncertain", "failed", "wrong_owner"]:
            state = states[name]
            claims[name] = Command(
                event_id=str(uuid4()),
                expected_version=state["version"],
                actor="careerpilot" if name == "wrong_owner" else "bear",
                action="claim",
                package_hash=state["package_hash"],
            ).model_dump(mode="json")
            adapter.simulate_event(state["application_id"], claims[name])
        claimed = synchronize(sessions, adapter)
        assert claimed["imported"] == 3 and claimed["conflicts"] == 1
        queued = {r[0]: json.loads(r[-2]) for r in adapter.read("Queue")[1:]}
        for name in ["confirmed", "uncertain", "failed"]:
            states[name] = queued[states[name]["application_id"]]
        for name in ["confirmed", "uncertain", "failed"]:
            state = states[name]
            evidence = None
            if name == "confirmed":
                evidence = {
                    "application_id": state["application_id"],
                    "attempt_id": state["attempt_id"],
                    "kind": "employer_receipt",
                    "reference": "sandbox://evidence/synthetic-only",
                    "receipt_id": "simulated-" + run,
                    "artifact_sha256": "b" * 64,
                    "captured_at": datetime.now(UTC),
                    "verified": True,
                    "simulated": True,
                }
            command = Command(
                event_id=str(uuid4()),
                expected_version=state["version"],
                actor="bear",
                action="result",
                attempt_id=state["attempt_id"],
                outcome="failed" if name == "failed" else "submitted",
                evidence=evidence,
                confirmed_no_submission=name == "failed",
                reason="synthetic_test",
            )
            adapter.simulate_event(state["application_id"], command.model_dump(mode="json"))
        # Deliberately tamper a test Queue cell; synchronization must retain the outbox.
        rows = adapter.read("Queue")
        index = next(i for i, r in enumerate(rows) if r[0] == states["confirmed"]["application_id"])
        original = rows[index].copy()
        tampered = original.copy()
        tampered[2] = "manual"
        adapter.write_row("Queue", index + 1, tampered)
        result = synchronize(sessions, adapter)
        assert result["imported"] == 3 and result["pending"] >= 1
        adapter.write_row("Queue", index + 1, original)  # Explicit repair of our test edit only.
        repaired = synchronize(sessions, adapter)
        assert repaired["pending"] == 0
        print(
            "Claim ownership, result reconciliation and Queue conflict recovery passed.", flush=True
        )
        with sessions() as s:
            final = {
                k: snapshot(s.get(Application, v["application_id"])) for k, v in states.items()
            }
        assert final["confirmed"]["status"] == "submitted"
        assert final["uncertain"]["status"] == "needs_verification"
        assert final["failed"]["status"] == "failed"
        assert final["wrong_owner"]["status"] == "approved"
        retry = Command(
            event_id=str(uuid4()),
            expected_version=final["uncertain"]["version"],
            actor="bear",
            action="claim",
            package_hash=final["uncertain"]["package_hash"],
        )
        adapter.simulate_event(final["uncertain"]["application_id"], retry.model_dump(mode="json"))
        rejected = synchronize(sessions, adapter)
        assert rejected["conflicts"] == 1
        replay = synchronize(sessions, adapter)
        assert replay["imported"] == 0 and replay["published"] == 0
        day = datetime.now(ZoneInfo(limits.timezone)).date().isoformat()
        with sessions() as s:
            counts = {
                k: usage(s, run, k, day)
                for k in ["eligibility", "preparation", "submission", "outreach"]
            }
            reservation_states = [
                r.status
                for r in s.scalars(
                    select(BudgetReservation).where(
                        BudgetReservation.budget_id == run, BudgetReservation.kind == "submission"
                    )
                )
            ]
            pending = s.scalar(
                select(func.count())
                .select_from(QueueOutbox)
                .where(QueueOutbox.delivered.is_(False))
            )
            conflicts = s.scalar(
                select(func.count()).select_from(QueueInbox).where(QueueInbox.outcome == "conflict")
            )
        assert counts == {"eligibility": 5, "preparation": 5, "submission": 3, "outreach": 0}
        assert sorted(reservation_states) == ["confirmed", "failed", "uncertain"]
        assert pending == 0
        budget_row = [run, json.dumps(limits.model_dump()), json.dumps(counts), "proposed_sandbox"]
        adapter.write_row("Budget", 2, budget_row)
        assert adapter.read("Budget")[1] == budget_row
        report = {
            "completed_at_utc": datetime.now(UTC).isoformat(),
            "transport": "real Google Sheets",
            "data": "synthetic only",
            "database": "careerpilot_integration_sandbox",
            "states": {k: v["status"] for k, v in final.items()},
            "budget_used": counts,
            "submission_reservations": sorted(reservation_states),
            "outbox_pending": pending,
            "inbox_conflicts": conflicts,
            "replay": replay,
            "bear_contacted": False,
            "real_submissions": 0,
            "emails_sent": 0,
            "initial": initial,
            "claims": claimed,
            "conflict_test": result,
            "repair": repaired,
            "uncertain_retry_rejected": True,
            "live_execution_authorized": False,
        }
        (ROOT / "docs/phase4_5_sheets_trial.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        (PRIVATE / "bear_test_application.json").write_text(
            json.dumps(final["awaiting_bear"], indent=2), encoding="utf-8"
        )
        print(
            "Real sandbox synchronization verified; synthetic Bear-review item left Approved.",
            flush=True,
        )
    engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Fixed application codes contain no source data; other errors are type-only.
        print(
            "Sandbox verification stopped: "
            + (str(exc) if isinstance(exc, ApplicationError) else type(exc).__name__),
            flush=True,
        )
        sys.exit(1)
