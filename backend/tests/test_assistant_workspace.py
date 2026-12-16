"""Private workspace acceptance; fictional files and isolated PostgreSQL only."""

import io
from datetime import UTC, datetime, timedelta

import pytest
from app.assistant import documents, notifications
from app.assistant.service import Workspace
from app.dashboard.api import create_dashboard
from app.dashboard.product import initialize
from docx import Document
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import text
from test_application_postgres import db  # noqa: F401


def cv():
    d = Document()
    for line in [
        "Alex Example",
        "https://example.org/projects",
        "Education",
        "BTech 2028",
        "Skills",
        "Python, SQL",
        "Projects",
        "Built a retrieval prototype with 12 documents.",
    ]:
        d.add_paragraph(line)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


@pytest.fixture
def workspace(db, tmp_path):  # noqa: F811
    initialize(db.kw["bind"])
    with db.begin() as s:
        s.execute(text("TRUNCATE dashboard_local.planning_state"))
    return Workspace(db, tmp_path)


def add_jd(w):
    body = "Required: Python and Kubernetes. Preferred: SQL.\n" + (
        "Work with the engineering team on retrieval tools and carefully evaluate model outputs. "
        * 4
    )
    w.change(
        lambda d: d.setdefault("documents", {}).update(
            {
                "jd": {
                    "id": "jd",
                    "kind": "jd",
                    "filename": "Fictional internship",
                    "text": body,
                    "uploaded_at": datetime.now(UTC).isoformat(),
                    "status": "user_pasted_job_description",
                    "version": 2,
                    "pages": [],
                }
            }
        )
    )
    return "jd"


def test_upload_compare_base_approval_generation_and_replay(workspace):
    w = workspace
    raw = cv()
    row = w.upload(raw, "cv.docx")
    assert row["status"] == "uploaded_unapproved" and not w.read().get("base_id")
    assert w.upload(raw, "cv.docx")["replayed"]
    with pytest.raises(ValueError, match="review_required"):
        w.approve_base(row["id"], row["sha256"], False)
    approval = w.approve_base(row["id"], row["sha256"], True)
    assert not approval["outreach_attachment_changed"] and not approval["external_use_approved"]
    key = add_jd(w)
    first = w.generate(key, "stable-operation")
    assert w.generate(key, "stable-operation") == first
    pdf = documents.extract(w.download(first["id"], "pdf").read_bytes(), "result.pdf")
    docx = documents.extract(w.download(first["id"], "docx").read_bytes(), "result.docx")
    for extracted in (pdf, docx):
        assert "Kubernetes" not in extracted["text"]
        assert "12 documents" in extracted["text"]
        assert "2028" in extracted["text"]
    assert "https://example.org/projects" in first["artifacts"]["links"]
    assert first["status"] == "draft_not_approved_for_sending"
    assert w.read()["base_id"] == row["id"]


def test_invalid_scanned_and_conflicting_uploads(workspace):
    with pytest.raises(ValueError):
        workspace.upload(b"not PDF", "resume.pdf")
    with pytest.raises(ValueError):
        documents.extract_bounded(b"x" * 100, "file.docx", 50)
    b = io.BytesIO()
    c = Canvas(b)
    c.showPage()
    c.save()
    row = workspace.upload(b.getvalue(), "scanned.pdf")
    assert row["extraction_status"] == "unreadable_or_scanned"
    with pytest.raises(ValueError, match="unreadable"):
        workspace.approve_base(row["id"], row["sha256"], True)
    diff = documents.comparison("CGPA 9.1\nPython", "CGPA 8.2\nPython")
    assert diff["new_or_changed"] == ["CGPA 9.1"] and diff["unchanged_lines"] == 1


def test_status_chat_does_not_execute_and_model_is_honest(workspace):
    w = workspace
    response = w.chat("What happened today?")
    assert not response["external_action"]
    assert response["records"]["application_stop"]
    assert response["sources"] and response["checked_at"]
    other = w.chat("Summarize my experience")
    assert other["model_result"] is None
    assert "AI chat needs setup" in other["text"]


def message(mid, body, at, category="interview"):
    return {
        "id": mid,
        "thread_id": "thread",
        "subject": "Interview",
        "body": body,
        "received_at": at.isoformat(),
        "category": category,
        "url": "https://example.org/message",
    }


def test_notifications_replay_supersession_catchup_and_ambiguity():
    now = datetime(2026, 12, 13, 10, tzinfo=UTC)
    old = message("a", "Interview confirmed 2026-12-13T12:00:00+00:00", now - timedelta(days=2))
    data = notifications.sync({}, [old], now)
    assert len(data["alerts"]) == 3
    assert any(a.get("catch_up") for a in notifications.visible(data, now))
    newer = message("b", "Interview rescheduled; please choose a slot", now)
    notifications.sync(data, [old, newer], now)
    notifications.sync(data, [old, newer], now)
    visible = notifications.visible(data, now)
    assert len(visible) == 1 and visible[0]["source_id"] == "b"
    assert visible[0]["time_requires_confirmation"]
    unclear = message("c", "Interview tomorrow at 10", now)
    assert notifications.classify(unclear)["confirmed_at"] is None
    assert notifications.classify(unclear)["kind"] == "interview_invitation"
    testid = notifications.test_alert(data, "one-test", now)
    assert testid == notifications.test_alert(data, "one-test", now)
    assert data["alerts"][testid]["test"]


def test_authenticated_upload_and_browser_notification_claim(workspace):
    app = create_dashboard(
        workspace.sessions.kw["bind"],
        "x" * 40,
        port=8016,
        assistant_config={"storage_root": workspace.root},
    )
    with TestClient(app, base_url="http://127.0.0.1:8016") as client:
        assert client.get("/api/product/assistant").status_code == 401
        headers = {"Origin": "http://127.0.0.1:8016"}
        assert client.post("/login", json={"token": "x" * 40}, headers=headers).status_code == 200
        assert (
            client.post(
                "/api/product/assistant/upload",
                content=cv(),
                headers={**headers, "X-Document-Name": "cv.docx"},
            ).status_code
            == 200
        )
        path = "/api/product/assistant/alerts"
        result = client.post(path, json={"action": "test", "id": "test-operation"}, headers=headers)
        key = result.json()["id"]
        assert client.post(path, json={"action": "claim", "id": key}, headers=headers).json()[
            "claimed"
        ]
        assert not client.post(path, json={"action": "claim", "id": key}, headers=headers).json()[
            "claimed"
        ]
        assert (
            client.post(
                path, json={"action": "preferences", "hours": [0]}, headers=headers
            ).status_code
            == 409
        )
        assert client.get("/api/product/assistant/download/invalid/pdf").status_code == 409


def test_named_date_requires_explicit_timezone_and_invitation_is_not_booking():
    now = datetime(2026, 12, 13, tzinfo=UTC)
    item = message("named", "Interview confirmed December 15, 2026 at 3:00 PM IST", now)
    assert notifications.classify(item)["confirmed_at"] == "2026-12-15T15:00:00+05:30"
    item["body"] = "Interview invitation December 15, 2026 at 3:00 PM IST"
    assert notifications.classify(item)["confirmed_at"] is None


def test_reflow_preserves_facts_and_plain_reply_is_not_a_question():
    same = documents.comparison(
        "Built a retrieval tool with 12 documents.", "Built a retrieval tool\nwith 12 documents."
    )
    assert not same["requires_review"]
    item = message(
        "thanks", "Thank you for your enquiry.", datetime.now(UTC), category="recruiter_reply"
    )
    item["subject"] = "Thank you"
    result = notifications.classify(item)
    assert result["kind"] == "recruiter_reply" and not result["requires_action"]
    item["body"] = "Interview confirmed December 15, 2026 at 3:00 PM"
    assert notifications.classify(item)["confirmed_at"] is None


def test_chat_model_schema_grounding_and_private_authority(workspace):
    from app.intelligence.runtime import Intelligence, ModelConfig
    from app.intelligence.tasks import Conversation

    class SyntheticProvider:
        calls = 0
        last_usage = {"prompt_tokens": 20, "completion_tokens": 15}

        def assess(self, payload, schema):
            self.calls += 1
            return {
                "paragraphs": [{"text": "Python is supported.", "source_ids": ["profile"]}],
                "missing_evidence": ["Production deployment is not established."],
            }

    provider = SyntheticProvider()
    payload = {"sources": [{"id": "profile", "text": "Python"}]}
    config = ModelConfig(provider="openai", model="synthetic-contract-test", paid_authorized=True)
    intelligence = Intelligence(workspace.sessions, config, provider)
    assert (
        intelligence.run("chat", payload, private=True)["reason"]
        == "remote_inference_not_authorized"
    )
    assert provider.calls == 0
    config = ModelConfig(provider="local", model="synthetic-contract-test")
    intelligence = Intelligence(workspace.sessions, config, provider)
    assert intelligence.run("chat", payload)["output"]["paragraphs"]
    assert intelligence.run("chat", payload)["cached"] and provider.calls == 1
    with pytest.raises(ValueError, match="unsupported_numeric"):
        Conversation(
            paragraphs=[{"text": "12 years", "source_ids": ["profile"]}], missing_evidence=[]
        ).grounded(payload["sources"])


def test_concurrent_generation_integrity_and_upload_no_profile_mutation(workspace):
    from concurrent.futures import ThreadPoolExecutor

    w = workspace
    row = w.upload(cv(), "resume.docx")
    w.approve_base(row["id"], row["sha256"], True)
    key = add_jd(w)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: w.generate(key, "same-concurrent-action"), range(2)))
    assert results[0]["artifacts"] == results[1]["artifacts"]
    assert len(w.read()["generated"]) == 1
    assert w.profile == {}
    assert w.download(results[0]["id"], "docx").exists()
