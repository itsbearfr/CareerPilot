"""Canonical assisted records and grounded model orchestration; no external transport."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from app.applications import assisted
from app.applications.domain import ApplicationError
from app.intelligence.runtime import Intelligence, ModelConfig
from app.intelligence.tasks import Extraction, WritingPlan, compose
from app.models import Application, ApplicationHistory, InferenceRecord, QueueOutbox
from sqlalchemy import func, select
from test_application_postgres import db  # noqa: F401

PACKAGE = {
    "kind": "synthetic_demo",
    "url": "https://fixture.invalid/apply",
    "track": "summer_2027",
    "job_key": "synthetic:assisted",
    "company": "Fixture Company",
    "title": "AI Internship",
    "answers": [],
    "blockers": [],
    "package_hash": "a" * 64,
}


def test_assisted_receipt_replay_and_audit(db):  # noqa: F811
    with db.begin() as s:
        a = assisted.prepare(s, PACKAGE, "assisted:create")
    with db.begin() as s:
        result = assisted.record(
            s,
            a["application_id"],
            1,
            "assisted:receipt",
            "submitted",
            "https://fixture.invalid/receipt/123",
            "Employer receipt 123",
            receipt_confirmed=True,
        )
    with db.begin() as s:
        replay = assisted.record(
            s,
            a["application_id"],
            1,
            "assisted:receipt",
            "submitted",
            "https://fixture.invalid/receipt/123",
            "Employer receipt 123",
            receipt_confirmed=True,
        )
        assert replay == result
        assert result["details"]["simulated"] and not result["details"]["provider_verified"]
        assert s.scalar(select(func.count()).select_from(Application)) == 1
        assert s.scalar(select(func.count()).select_from(ApplicationHistory)) == 2
        assert s.scalar(select(func.count()).select_from(QueueOutbox)) == 2


def test_assisted_unknown_no_false_receipt(db):  # noqa: F811
    with db.begin() as s:
        a = assisted.prepare(s, PACKAGE, "assisted:create")
        r = assisted.record(
            s, a["application_id"], 1, "assisted:unknown", "uncertain", "", "Browser closed"
        )
        assert r["status"] == "needs_verification"
    with db.begin() as s, pytest.raises(ApplicationError, match="receipt"):
        assisted.record(
            s, a["application_id"], 2, "assisted:bad", "submitted", "", "I think it worked"
        )


def test_assisted_concurrent_duplicate_creation(db):  # noqa: F811
    def run(i):
        with db.begin() as s:
            return assisted.prepare(s, PACKAGE, f"assisted:parallel:{i}")["application_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert len(set(pool.map(run, range(2)))) == 1


class Provider:
    last_usage = {"prompt_tokens": 100, "completion_tokens": 20}

    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail

    def assess(self, payload, schema):
        self.calls += 1
        if self.fail:
            raise TimeoutError()
        return {
            "requirements": [
                {"kind": "required_skill", "value": "Python", "quote": "Python required"}
            ],
            "ambiguities": [],
        }


def test_grounded_model_cache_and_actual_usage(db):  # noqa: F811
    provider = Provider()
    config = ModelConfig(provider="local", model="synthetic-transport")
    service = Intelligence(db, config, provider)
    first = service.run("extract", {"source": "Python required"})
    second = service.run("extract", {"source": "Python required"})
    assert first["output"] == second["output"] and second["cached"] and provider.calls == 1
    with db() as s:
        row = s.get(InferenceRecord, first["record_id"])
        assert row.input_tokens == 100 and row.output_tokens == 20


def test_remote_authority_and_uncertain_cost(db):  # noqa: F811
    p = Provider(True)
    config = ModelConfig(
        provider="openai",
        model="synthetic-transport",
        daily_budget_microusd=100000,
        input_microusd_per_token=1,
        output_microusd_per_token=2,
    )
    service = Intelligence(db, config, p)
    assert (
        service.run("extract", {"source": "Python required"})["reason"]
        == "remote_inference_not_authorized"
    )
    assert p.calls == 0
    config.paid_authorized = True
    assert (
        service.run("extract", {"source": "Python required"}, private=True)["reason"]
        == "remote_inference_not_authorized"
    )
    service.run("extract", {"source": "Python required"})
    result = service.run("extract", {"source": "Python required"})
    assert p.calls == 1 and result["reason"] == "prior_inference_unresolved_no_retry"
    with db() as s:
        row = s.scalar(select(InferenceRecord))
        assert (
            row.status == "uncertain" and row.actual_microusd is None and row.reserved_microusd > 0
        )


def test_grounding_rejects_invented_qualification_and_composes_exact_facts():
    with pytest.raises(ValueError, match="ungrounded"):
        Extraction(
            requirements=[{"kind": "required_skill", "value": "Java", "quote": "Python required"}],
            ambiguities=[],
        ).grounded("Python required")
    with pytest.raises(ValueError, match="unsupported_fact"):
        compose(
            WritingPlan(fact_ids=["invented"], company_fact_ids=[], template="screening"),
            {},
            {},
            "Intern",
        )
    result = compose(
        WritingPlan(fact_ids=["skill"], company_fact_ids=[], template="screening"),
        {"skill": "I use Python."},
        {},
        "Intern",
    )
    assert result["text"] == "I use Python." and result["requires_review"]


def test_uncertain_report_reserves_and_only_evidenced_reconciliation_releases(db):  # noqa: F811
    from app.models import BudgetReservation

    with db.begin() as s:
        a = assisted.prepare(s, PACKAGE, "hold:create")
        result = assisted.record(
            s, a["application_id"], 1, "hold:unknown", "uncertain", "", "No receipt"
        )
        assert s.get(BudgetReservation, result["details"]["reservation_id"]).status == "uncertain"
    with db.begin() as s, pytest.raises(ApplicationError, match="non_submission_evidence"):
        assisted.record(s, a["application_id"], 2, "hold:bad", "not_submitted", "", "Probably not")
    with db.begin() as s:
        result = assisted.record(
            s,
            a["application_id"],
            2,
            "hold:resolved",
            "not_submitted",
            "https://fixture.invalid/no-attempt",
            "Employer confirms no attempt",
            receipt_confirmed=True,
        )
        assert s.get(BudgetReservation, result["details"]["reservation_id"]).status == "released"


def test_review_bound_to_package_and_sandbox_worker_cannot_mutate(db):  # noqa: F811
    from app.applications.domain import digest
    from app.applications.service import Command, execute

    package = {k: v for k, v in PACKAGE.items() if k != "package_hash"}
    package["package_hash"] = digest(package)
    with db.begin() as s:
        a = assisted.prepare(s, package, "review:create")
        assisted.accept_review(s, a["application_id"], 1, "review:accept")
        assert s.get(Application, a["application_id"]).approved_hash == package["package_hash"]
    with db.begin() as s, pytest.raises(ApplicationError, match="sandbox_command"):
        execute(
            s,
            a["application_id"],
            Command(
                event_id="sandbox-event",
                action="transition",
                actor="manual",
                expected_version=2,
                target="approved",
            ),
            datetime.now(UTC),
        )
    package = {**package, "version": 2}
    package["package_hash"] = digest({k: v for k, v in package.items() if k != "package_hash"})
    with db.begin() as s:
        assisted.prepare(s, package, "review:changed")
        assert s.get(Application, a["application_id"]).approved_hash is None


def test_parallel_inference_identity_claim_is_durable(db):  # noqa: F811
    from threading import Event

    entered, release = Event(), Event()

    class Blocking(Provider):
        def assess(self, payload, schema):
            entered.set()
            assert release.wait(10)
            return super().assess(payload, schema)

    p = Blocking()
    config = ModelConfig(provider="local", model="synthetic-concurrent")
    one, two = Intelligence(db, config, p), Intelligence(db, config, p)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(one.run, "extract", {"source": "Python required"})
        assert entered.wait(10)
        duplicate = two.run("extract", {"source": "Python required"})
        assert duplicate["reason"] == "prior_inference_unresolved_no_retry"
        release.set()
        assert future.result()["output"]
    assert p.calls == 1
