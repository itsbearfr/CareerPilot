"""Offline Stage 2 analysis/persistence/replay; never loads OAuth or calls Gmail."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.applications.domain import digest  # noqa: E402
from app.models import (  # noqa: E402
    Application,
    ApplicationHistory,
    BudgetReservation,
    CommunicationNotification,
    IncomingCommunication,
)
from app.outreach.historical_review import analyze, normalize, store_review  # noqa: E402
from phase3 import database  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def main():
    private = ROOT / "private/phase4_5"
    batch = json.loads((private / "gmail_historical_messages.json").read_text("utf-8"))
    labels = json.loads((private / "gmail_historical_test_labels.json").read_text("utf-8"))
    approval = json.loads((private / "gmail_message_read_approval.json").read_text("utf-8"))
    expected = {x["message_id"]: x for x in labels["expected"]}
    assert (
        {m["resource"]["id"] for m in batch["messages"]}
        == set(expected)
        == {t["message_id"] for t in approval["targets"]}
    )
    assert batch["account"] == approval["expected_account"] and batch["historical_test_only"]
    engine = database("careerpilot_gmail_review")
    sessions = sessionmaker(engine)
    items = []
    report_items = []
    for index, wrapped in enumerate(batch["messages"], 1):
        assert digest(wrapped["resource"]) == wrapped["sha256"]
        msg = normalize(wrapped["resource"])
        result = analyze(msg)
        target = expected[msg.id]
        private_result = {
            "message": msg.model_dump(mode="json"),
            "result": result,
            "user_test_label": target,
        }
        (private / f"gmail_analysis_{index}.json").write_text(
            json.dumps(private_result, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        with sessions.begin() as s:
            stored = store_review(s, batch["account"], msg, result)
        items.append((msg, result))
        analysis = result["analysis"]
        company_match = analysis["company"] == target["company"]
        role_match = (
            analysis["role"] is None
            if target["role"] is None
            else bool(analysis["role"] and analysis["role"].startswith(target["role"]))
        )
        report_items.append(
            {
                "sample": index,
                "category": analysis["category"],
                "expected_category": target["category"],
                "category_match": analysis["category"] == target["category"],
                "company_extracted_matches_test_label": company_match,
                "role_matches_label_or_retains_missing": role_match,
                "role_source_has_additional_qualifier": bool(
                    target["role"] and analysis["role"] != target["role"]
                ),
                "thread_id_present": bool(msg.thread_id),
                "association": stored["association"],
                "required_action_count": len(analysis["required_actions"]),
                "deadline_candidates": len(result["dates"]),
                "deadline_timezone_missing": any(not d.get("timezone") for d in result["dates"]),
                "deadline_needs_review": any(d["needs_review"] for d in result["dates"]),
                "sent_date_offset_preserved": msg.sent_at is not None,
                "new_message_record": stored["created"],
                "historical_actionable": False,
            }
        )

    def counts():
        with sessions() as s:
            return {
                "messages": s.scalar(select(func.count()).select_from(IncomingCommunication)),
                "notification_previews": s.scalar(
                    select(func.count()).select_from(CommunicationNotification)
                ),
                "dispatchable_notifications": s.scalar(
                    select(func.count())
                    .select_from(CommunicationNotification)
                    .where(CommunicationNotification.status == "pending")
                ),
                "applications": s.scalar(select(func.count()).select_from(Application)),
                "application_history": s.scalar(
                    select(func.count()).select_from(ApplicationHistory)
                ),
                "budget_reservations": s.scalar(
                    select(func.count()).select_from(BudgetReservation)
                ),
            }

    before = counts()
    replayed = []
    for msg, result in items:
        with sessions.begin() as s:
            replayed.append(store_review(s, batch["account"], msg, result))
    after = counts()
    assert before == after and not any(r["created"] for r in replayed)
    assert after["messages"] == 3 and after["notification_previews"] == 3
    assert (
        after["dispatchable_notifications"]
        == after["applications"]
        == after["application_history"]
        == after["budget_reservations"]
        == 0
    )
    assert all(
        r["category_match"]
        and r["company_extracted_matches_test_label"]
        and r["role_matches_label_or_retains_missing"]
        for r in report_items
    )
    report = {
        "samples": report_items,
        "selected_category_matches": 3,
        "selected_sample_count": 3,
        "method": "deterministic rules; selected historical examples, not an accuracy benchmark",
        "database": "careerpilot_gmail_review",
        "counts_before_replay": before,
        "counts_after_replay": after,
        "replay_new_records": sum(r["created"] for r in replayed),
        "live_notifications_sent": 0,
        "links_opened": 0,
        "attachments_downloaded": 0,
        "emails_sent": 0,
        "calendar_events_created": 0,
        "application_state_changes": 0,
        "historical_only": True,
        "stage3_authorized": False,
        "personal_content_in_database": False,
        "private_analysis_available": True,
    }
    (ROOT / "docs/phase4_5_gmail_historical_verification.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    engine.dispose()
    print(json.dumps(report))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("Historical verification stopped; type only: " + type(e).__name__)
        sys.exit(1)
