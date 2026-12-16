# ruff: noqa: F811
from uuid import uuid4

import pytest
from app.applications.domain import ApplicationError
from app.browser.campaign import run
from app.campaigns import execution
from app.campaigns.cycle import Services, tick
from app.dashboard.product import state
from app.models import ApplicationAttempt
from sqlalchemy import select
from test_browser_worker import browser_db, db  # noqa: F401
from test_campaign_execution import ADAPTER, DOCUMENT, asset_loader, setup

pytestmark = [pytest.mark.integration, pytest.mark.browser]


def test_discover_rank_prepare_apply_monitor_report_progression_and_replay(browser_db):
    budget, _, scope, app_id = setup(browser_db)
    key = uuid4().hex
    calls = []

    def evaluate(job):
        calls.append("evaluate:" + job["suffix"])
        return {"eligibility": "eligible", "score": 90 if job["suffix"] == "unsupported" else 80}

    def prepare(job, evaluation):
        calls.append("prepare:" + job["suffix"])
        if job["suffix"] == "unsupported":
            raise ApplicationError("portal_unsupported")
        return execution.admit(browser_db, app_id, budget, scope)

    def apply(job):
        return run(
            browser_db, job, asset_loader=asset_loader, adapter=ADAPTER, local_document=DOCUMENT
        )

    def outreach():
        raise ApplicationError("unknown_legacy_capacity")

    services = Services(
        discover=lambda: [{"key": key + x, "suffix": x} for x in ["good", "unsupported", "good"]],
        evaluate=evaluate,
        prepare=prepare,
        apply=apply,
        outreach=outreach,
        monitor=lambda: {"mode": "synthetic_monitor", "new_messages": 0},
    )
    result = tick(browser_db, budget, services)
    assert result["evaluated"] == 2 and len(result["results"]) == 1
    assert result["results"][0]["result"]["kind"] == "confirmed"
    assert calls[-2:] == ["prepare:unsupported", "prepare:good"]
    assert result["monitor"]["new_messages"] == 0
    assert {i["key"] for i in result["interventions"]} == {key + "unsupported", "outreach"}
    again = tick(browser_db, budget, services)
    assert again["evaluated"] == 0
    assert again["results"][0]["result"] is None
    assert execution.publish_results(browser_db) == 1
    assert execution.publish_results(browser_db) == 0
    with browser_db.begin() as s:
        assert len(s.scalars(select(ApplicationAttempt)).all()) == 1
        assert state(s).data["campaign_reports"][-1] == again
