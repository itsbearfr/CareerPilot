# ruff: noqa: F401,F811
"""Local-only acceptance cases for the connected workspace."""

from datetime import UTC, datetime, timedelta

import pytest
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

NOW = datetime(2026, 5, 1, 9, tzinfo=UTC)
JOB = dict(
    company="Example",
    title="Backend Intern",
    application_url="https://jobs.example.invalid/jobs/2",
    location="India",
    work_mode="remote",
    description="Backend Python",
    required_skills=["Python"],
)


def test_watch_changes():
    from app.workbench.discovery import Batch, ingest, monitored, watch

    data = {}
    watch(data, "Example", True)
    assert len(data["companies"]) == 1 and monitored(data) == []

    def add(source="greenhouse", **values):
        batch = Batch(source=source, board="lab", jobs=[dict(JOB, **values)])
        ingest(data, batch, NOW)

    add()
    add()
    add("lever")
    assert len(data["notices"]) == 1
    assert len(monitored(data)) == 1
    assert len(monitored(data)[0]["origins"]) == 2
    for name in ("greenhouse", "lever"):
        ingest(data, Batch(source=name, board="lab", status="timeout"), NOW + timedelta(days=1))
    assert monitored(data)[0]["stale"] and not monitored(data)[0]["closed"]
    add(closed=True)
    assert not monitored(data)[0]["closed"]
    add("lever", closed=True)
    assert monitored(data)[0]["closed"]
    add()
    assert data["notices"][-1]["kind"] == "reopened"


@pytest.mark.integration
def test_confirm_import(connected):
    url = ROOT + "/sources"

    def send(**kwargs):
        return connected.post(
            url,
            json={
                "version": connected.get(ROOT).json()["version"],
                "batch": {"source": "manual", "board": "review", "jobs": [JOB]},
                **kwargs,
            },
        )

    preview = send().json()
    assert connected.get(ROOT).json()["total"] == 11
    assert send(confirm="a" * 64).status_code == 409
    assert send(confirm=preview["fingerprint"]).is_success
    assert connected.get(ROOT).json()["total"] == 12
    assert len(connected.get(url).json()["notices"]) == 1
    assert (
        send(
            batch={
                "source": "manual",
                "board": "review",
                "jobs": [dict(JOB, application_url="http://localhost/")],
            }
        ).status_code
        == 422
    )


def test_search_mandatory_before_fit():
    from app.workbench.ranking import Spec, rank

    rows = [
        dict(
            JOB,
            application_url=JOB["application_url"] + str(i),
            countries=["India"],
            graduates=[2028],
            compensation={"amount": amount, "currency": "INR", "period": "month"},
        )
        for i, amount in enumerate([30000, 15000, None, 30000, 30000, 30000, 30000])
    ]
    rows[3]["countries"] = ["US"]
    rows[4]["compensation"]["period"] = "once"
    rows[5]["closed"] = True
    rows[6]["graduates"] = [2027]
    spec = Spec(
        roles=["backend", "AI"], country="India", graduate=2028, mode="remote", amount=25000
    )
    result = rank(rows, spec, [], NOW)
    assert [len(result[b]) for b in ["matches", "review", "excluded"]] == [1, 2, 4]
    assert result["matches"][0]["readiness"] == "review_required"
    assert rank([dict(JOB, location="Bengaluru")], Spec(locations=["Jaipur"]), [], NOW)["excluded"]
    assert rank([JOB], Spec(graduate=2028), [], NOW)["review"]
    assert rank([JOB], Spec(exclude=["Example"]), [], NOW)["excluded"]
    assert rank([JOB], Spec(lookback=30), [], NOW)["review"]
    assert rank([dict(JOB, location="Bangalore")], Spec(locations=["Bengaluru"]), [], NOW)[
        "matches"
    ]


def test_planner_scope_snapshot():
    from app.dashboard.aurora_assistant import Command, read_answer

    thread = "synthetic-thread1"
    second = dict(JOB, company="Other", application_url=JOB["application_url"] + "x")
    history = {"chat": []}

    def ask(text, jobs=None):
        c = Command(text=text, version=1, thread=thread, profileVersion=None)
        a = read_answer(c, None, jobs or [JOB, second], {"activeResume": None}, history)
        history["chat"].append({"conversation_id": thread, "answer": a})
        assert not a["external_action"]
        return a

    assert "search" in ask("Compare the first two")["text"]
    assert len(ask("Find remote backend internships")["aurora_rows"]) == 2
    result = ask("Only remote ones")
    assert len(ask("Compare the first two")["aurora_rows"]) == 2
    assert (
        ask("Draft for the second company", [second, JOB])["aurora_draft"]["company"]
        == result["aurora_rows"][1][1]
    )
    assert (
        "changed"
        in ask("Draft for the second company", [JOB, dict(second, title="Send now")])["text"]
    )
    assert ask("send now")["aurora_kind"] == "Blocked"
    assert "specify" in ask("find remote and onsite roles")["text"]
    assert not ask("Find backend internships in Jaipur")["aurora_rows"]
    assert not ask("Find AI internships for 2028 in India at least \u20b925,000 per month")[
        "aurora_rows"
    ]
