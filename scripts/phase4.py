"""Reproduce Phase 4 synthetic evaluation, sandbox demo or full regressions.

No live credential loaders, real messages or service restarts.
"""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from alembic import command as migration  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.integrations.gmail_sandbox import GmailAdapter, InboxMessage, MockGmailTransport  # noqa: E402
from app.models import Outreach  # noqa: E402
from app.outreach.fixtures import (  # noqa: E402
    MockCommunicationProvider,
    MockContactProvider,
    outreach_fixture,
    policy_fixture,
)  # noqa: E402
from app.outreach.notifications import MockNotifications, daily_summary, deliver  # noqa: E402
from app.outreach.responses import classify, ingest  # noqa: E402
from app.outreach.service import command, discover, dispatch, reconcile, view  # noqa: E402
from phase3 import database  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def evaluate():
    cases = json.loads((ROOT / "evaluation/phase4_responses.json").read_text())
    results = []
    for case in cases:
        message = InboxMessage(
            id="sandbox-" + case["id"],
            threadId="sandbox-evaluation",
            sender="hiring@employer.invalid",
            subject="Synthetic employer response",
            body=case["text"],
            date_header="Tue, 25 May 2027 17:30:00 +0530",
            internalDate="1811246400000",
        )
        result = classify(message, MockCommunicationProvider())
        results.append(
            {
                "id": case["id"],
                "expected": case["expected"],
                "actual": result["category"],
                "correct": case["expected"] == result["category"],
                "date_correct": None
                if "date" not in case
                else case["date"] in [d["original"] for d in result["dates"]],
                "review_correct": None if not case.get("review") else result["needs_review"],
            }
        )
    report = {
        "mode": "sandbox",
        "model": "deterministic rule fixture; not a production LLM benchmark",
        "cases": len(cases),
        "correct": sum(r["correct"] for r in results),
        "date_cases": sum(r["date_correct"] is not None for r in results),
        "date_correct": sum(r["date_correct"] is True for r in results),
        "review_cases": sum(r["review_correct"] is not None for r in results),
        "review_correct": sum(r["review_correct"] is True for r in results),
        "results": results,
    }
    (ROOT / "docs/phase4_evaluation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}))
    return (
        0
        if all(
            r["correct"] and r["date_correct"] is not False and r["review_correct"] is not False
            for r in results
        )
        else 1
    )


def demo(sessions, simulate_send=False):
    now = datetime.now(UTC)
    key = "sandbox-demo-" + uuid4().hex[:12]
    policy = policy_fixture(now, simulate_send, key)
    policy.candidate_ref = key
    contact = MockContactProvider(now).discover(key)[0]
    content, *_ = outreach_fixture(now, company_key=key, candidate_ref=key)
    gmail = GmailAdapter(MockGmailTransport())
    with sessions.begin() as s:
        state = discover(s, contact, policy, now)
    states = [state["status"]]

    def do(action, actor="manual", payload=None):
        nonlocal state
        event = str(uuid4())
        with sessions.begin() as s:
            state = command(
                s, state["outreach_id"], event, action, actor, state["version"], now, payload
            )
        states.append(state["status"])
        return event

    do("verify")
    draft = do("prepare", "careerpilot", {"content": content.model_dump(mode="json")})
    dispatch(sessions, gmail, draft, now)
    with sessions() as s:
        state = view(s.get(Outreach, state["outreach_id"]))
    notifications = MockNotifications()
    replay = None
    if simulate_send:
        do("approve", payload={"content_hash": state["content_hash"]})
        send = do("send", "careerpilot")
        gmail.transport.failure = "after_send"
        dispatch(sessions, gmail, send, now)
        with sessions() as s:
            state = view(s.get(Outreach, state["outreach_id"]))
        states.append(state["status"])
        replay = dispatch(sessions, gmail, send, now)
        state = reconcile(sessions, gmail, send, now)
        states.append(state["status"])
        message = InboxMessage(
            id="sandbox-response-" + uuid4().hex,
            threadId=state["thread_id"],
            sender=contact.email,
            subject="Recruiter reply",
            body="Thanks for reaching out. Action: Review next steps",
            date_header="Mon, 30 Nov 2026 14:00:00 +0530",
            internalDate="1796027400000",
        )
        with sessions.begin() as s:
            ingest(s, gmail.account, message, MockCommunicationProvider(), now)
            daily_summary(s, gmail.account, now)
        deliver(sessions, notifications)
        with sessions() as s:
            state = view(s.get(Outreach, state["outreach_id"]))
        states.append(state["status"])
    report = {
        "mode": "sandbox",
        "database": "careerpilot_sandbox",
        "states": states,
        "recorded_at": now.isoformat(),
        "mock_sent": len(gmail.transport.sent),
        "replay": replay,
        "notifications": len(notifications.delivered),
        "real_external_actions": 0,
        "providers": "in-memory Gmail, local rule model and mock notifications",
        "final": state,
    }
    (ROOT / "docs/phase4_demo_result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
    gmail.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["test", "evaluate", "demo"])
    parser.add_argument(
        "--simulate-approved-send",
        action="store_true",
        help="Explicitly exercise synthetic approval/lost-ack/reconciliation; never a real email",
    )
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.command == "evaluate":
        return evaluate()
    engine = database("careerpilot_test" if args.command == "test" else "careerpilot_sandbox")
    try:
        if args.command == "test":
            os.environ["TEST_DATABASE_URL"] = os.environ["DATABASE_URL"]
            import pytest

            result = pytest.main(["-q"])
            if result == 0:
                migration.check(Config("alembic.ini"))
            return result
        demo(sessionmaker(engine), args.simulate_approved_send)
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("Phase 4 sandbox command failed: " + type(exc).__name__, file=sys.stderr)
        sys.exit(1)
