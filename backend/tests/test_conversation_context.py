"""Conversational behaviour and privacy boundaries; no external actions or network."""

import json
from copy import deepcopy

import pytest
from app.assistant import conversation
from app.assistant.intents import intent
from app.assistant.service import Workspace
from app.intelligence.runtime import ModelConfig
from app.intelligence.tasks import CareerConversation


def catalog():
    return [
        {
            "company": "Example Labs",
            "title": "Python Intern",
            "is_fixture": False,
            "application_url": "https://example.invalid/python",
            "description": "Required: Python. Preferred: SQL. Stipend not specified. " * 8,
            "observed_at": "2026-12-16T10:00:00Z",
        }
    ]


class Spy:
    def __init__(self, typed=False):
        self.config = ModelConfig(provider="groq", typed_chat_authorized=typed)
        self.calls = []

    def run(self, task, payload, *, private, **kwargs):
        if private:
            return {"mode": "deterministic_fallback", "reason": "private_content_stays_local"}
        self.calls.append((task, payload))
        return {
            "mode": "groq",
            "output": {
                "paragraphs": [
                    {
                        "text": "A source-grounded answer.",
                        "source_ids": [payload["sources"][0]["id"]] if payload["sources"] else [],
                    }
                ],
                "missing_evidence": [],
            },
        }


@pytest.fixture
def local_workspace(tmp_path):
    w = Workspace.__new__(Workspace)
    data = {
        "chat": [],
        "documents": {
            "secret": {
                "id": "secret",
                "kind": "cv",
                "text": "CV-CANARY-PRIVATE",
                "version": 1,
                "uploaded_at": "2026-12-16",
                "status": "approved_local_base",
            }
        },
    }
    w.root, w.catalog, w.profile = tmp_path, catalog(), {}
    w.embedder, w.intelligence, w.outreach_command = None, Spy(), None
    w.read = lambda: deepcopy(data)
    w.change = lambda fn: fn(data)
    w.operations = lambda: {
        "checked_at": "2026-12-16T10:00:00Z",
        "sources": [],
        "accepted_today": 1,
        "outreach_remaining": 19,
        "effective_ceiling": 20,
        "outreach_stop": False,
        "fresh_monitoring": True,
        "messages": [
            {
                "id": "mail",
                "thread_id": "thread",
                "subject": "Private mail",
                "body": "EMAIL-CANARY-PRIVATE",
                "received_at": "2026-12-16",
                "url": "https://mail.google.com/private",
            }
        ],
    }
    return w


def test_followup_resolves_same_job_but_gets_specific_prompt(local_workspace):
    w = local_workspace
    first = w.chat("Explain Example Labs", conversation_id="conversation-one")
    second = w.chat("What about the pay?", conversation_id="conversation-one")
    assert first["context_id"] == second["context_id"] == catalog()[0]["application_url"]
    assert w.intelligence.calls[0][1]["question"] != w.intelligence.calls[1][1]["question"]
    assert "compensation" in w.intelligence.calls[1][1]["question"]
    exported = json.dumps(w.intelligence.calls)
    assert "CV-CANARY" not in exported and "EMAIL-CANARY" not in exported
    assert "What about the pay?" not in exported


def test_new_conversation_does_not_inherit_context(local_workspace):
    w = local_workspace
    w.chat("Explain Example Labs", conversation_id="conversation-one")
    result = w.chat("What about the pay?", conversation_id="conversation-two")
    assert result["context_id"] is None and len(w.intelligence.calls) == 1


def test_selection_from_results_and_ambiguity():
    rows = catalog()
    turns = [{"answer": {"opportunities": rows}}]
    assert (
        conversation.resolve("Explain the first one", None, rows, {}, turns)[0]
        == rows[0]["application_url"]
    )
    rows.append(
        {**rows[0], "title": "Backend Intern", "application_url": "https://example.invalid/backend"}
    )
    key, message = conversation.resolve("Explain Example Labs", None, rows, {}, [])
    assert key is None and "several roles" in message
    assert conversation.resolve("https://unknown.invalid", None, rows, {}, [])[0] is None


def test_status_answers_actual_question_without_model(local_workspace):
    result = local_workspace.chat("why is it not sending emails?")
    assert "19 slot" in result["text"] and "not a cleared queue" in result["text"]
    assert local_workspace.intelligence.calls == [] and not result["external_action"]


def test_local_cv_comparison_does_not_send_cv_or_change_facts(local_workspace):
    w = local_workspace
    before = w.read()
    w.chat("Explain Example Labs", conversation_id="conversation-one")
    result = w.chat("Am I a good fit?", conversation_id="conversation-one")
    assert result["mode"] == "local_candidate_comparison"
    assert len(w.intelligence.calls) == 1
    assert w.read()["documents"] == before["documents"]


@pytest.mark.parametrize(
    "text", ["Yes", "do it again", "continue", "don't send emails", "did you send it?"]
)
def test_memory_never_invents_send_permission(local_workspace, text):
    w = local_workspace
    w.change(
        lambda d: d["chat"].append(
            {"question": "Send 1 email", "answer": {"mode": "outreach_command"}}
        )
    )
    calls = []
    w.outreach_command = lambda **kw: calls.append(kw)
    assert not w.chat(text)["external_action"]
    assert not calls


def test_interview_preparation_on_job_is_not_misrouted_to_inbox(local_workspace):
    w = local_workspace
    result = w.chat("Help me prepare for the interview", context_id=catalog()[0]["application_url"])
    assert "records" not in result
    assert "preparation topics" in w.intelligence.calls[0][1]["question"]


def test_typed_chat_needs_separate_permission_and_only_includes_shared_history(local_workspace):
    w = local_workspace
    w.chat("CV-CANARY-PRIVATE-QUESTION")
    assert not w.intelligence.calls
    w.intelligence = Spy(typed=True)
    w.chat("What is RAG?")
    w.chat("Explain that more simply")
    task, payload = w.intelligence.calls[-1]
    assert task == "career_chat" and payload["question"] == "Explain that more simply"
    assert payload["conversation"][0]["question"] == "What is RAG?"
    raw = json.dumps(w.intelligence.calls)
    assert "CV-CANARY" not in raw and "EMAIL-CANARY" not in raw
    assert len(payload["conversation"]) == 1


def test_model_cannot_claim_action_or_cite_private_sources():
    for text, ids in [("I sent your application.", []), ("Great fit", ["private-cv"])]:
        with pytest.raises(ValueError):
            CareerConversation(paragraphs=[{"text": text, "source_ids": ids}]).grounded([])


@pytest.mark.parametrize(
    "question",
    ["What is RAG?", "Help me prepare for an internship interview", "How can I improve my Python?"],
)
def test_advice_is_not_a_keyword_catalog_or_inbox_query(question):
    assert intent(question)["kind"] == "conversation"


def test_default_typed_chat_permission_is_off():
    assert ModelConfig().typed_chat_authorized is False


@pytest.mark.parametrize(
    "question",
    [
        "Explain retrieval augmented generation in two short sentences.",
        "Use short sentences",
        "Explain a technical presentation",
        "What is representation learning?",
    ],
)
def test_words_containing_sent_do_not_route_to_email_status(local_workspace, question):
    w = local_workspace
    w.intelligence = Spy(typed=True)
    result = w.chat(question)
    assert result["mode"] == "groq" and "records" not in result
    assert w.intelligence.calls[-1][0] == "career_chat"
