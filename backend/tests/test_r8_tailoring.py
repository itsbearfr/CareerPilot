"""R8 role binding, positive and negative controls."""
# ruff: noqa: F401,F811

import pytest
from app.opportunities.identity import legacy_key
from app.workbench.samples import seed
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import ask
from test_r6_conversation import PREP, Q

PATH = ROOT + "/studio/draft"


@pytest.mark.integration
def test_second_survives_reorder(connected):
    from app.workbench.samples import catalogue

    c = connected
    rows = catalogue()
    c.app.state.catalog = rows
    seed(c)
    ask(c, Q)
    src = ask(c, "Prepare a CV for the second")
    args = dict(key=src["context"]["key"], turn=src["id"], preset="backend")
    rows.reverse()
    p = c.post(PATH, json=args)
    assert p.status_code == 200
    assert p.json()["key"] == args["key"]
    row = next(j for j in rows if legacy_key(j) == args["key"])
    row["description"] = "Different role requirements"
    assert c.post(PATH, json=args).status_code == 409
    row["closed"] = True
    assert c.post(PATH, json={**args, "turn": None}).status_code == 409
    rows.remove(row)
    assert c.post(PATH, json=args).status_code == 409


@pytest.mark.integration
def test_pasted_and_revalidation(connected):
    c = connected
    v = seed(c)
    before = len(c.app.state.catalog)
    args = dict(
        pasted="Required: FastAPI, Redis\nPreferred: SQL\nUnclear: operations", preset="backend"
    )

    def send(**changes):
        return c.post(PATH, json={**args, **changes})

    doc = send().json()
    assert doc["assessment"]["eligibility"] == "unverified"
    assert [r["status"] for r in doc["coverage"]] == [
        "supported",
        "missing",
        "supported",
        "missing",
    ]
    args.update(binding=doc["binding"], choices=doc["choices"], action="save")
    item = send().json()
    assert item["number"] == 1 and len(c.app.state.catalog) == before
    assert send(pasted="Different listing").status_code == 409
    assert send(action="restore", previous=item["id"]).json()["number"] == 2
    assert (
        send(choices=[dict(x, action="edit", text="Invented") for x in doc["choices"]]).status_code
        == 422
    )
    assert send(choices=[]).status_code == 422
    c.post(
        ROOT + "/studio/library/review",
        json=dict(expected_version=v["version"], retire={v["facts"][0]["id"]: "withdrawn"}),
    ).raise_for_status()
    assert send().status_code == 409
    assert send(action="reopen", previous=item["id"]).json()["stale"]
    assert send(action="restore", previous=item["id"]).status_code == 409


@pytest.mark.parametrize("kind", ["ai", "backend", "ml", "data"])
def test_held_back_names_and_wrong_fact(kind):
    from app.workbench.library import Entry, record
    from app.workbench.samples import listing
    from app.workbench.tailoring import Choice, candidates, compose, coverage, defaults
    from fastapi import HTTPException

    a, b = {
        "ai": ("retrieval", "Implemented retrieval for the team prototype"),
        "backend": ("API", "Added API endpoints for a team prototype"),
        "ml": ("evaluation", "Implemented evaluation on unseen data"),
        "data": ("pipeline", "Designed a synthetic data pipeline"),
    }[kind]
    facts = [
        record(
            Entry(
                kind="project",
                value=a + " " + "Unused " * 18,
                scope="Team prototype",
                contribution="I did not deploy " + a,
            ),
            None,
        ),
        record(
            Entry(
                kind="project",
                value="Tide",
                scope="Team prototype",
                contribution="I " + b[0].lower() + b[1:],
            ),
            None,
        ),
    ]
    for f in facts:
        f.status = "confirmed"
    job = listing(17, required_skills=[a, "Kafka"], description="Preferred: training")
    rows = candidates(job, facts, {}, kind)
    assert rows[0]["fact"] == facts[1].id
    assert rows[1]["suggestion"] == rows[1]["original"]
    decisions = defaults(rows)
    assert decisions[1].action == "omit"
    assert coverage(job, rows, decisions)[1]["status"] == "missing"
    decisions[0] = Choice(id=rows[0]["id"], action="edit", text=rows[0]["suggestion"])
    assert compose(rows, decisions)[-1]["text"] == b + "."
    decisions[1] = Choice(id=rows[1]["id"], action="edit", text=rows[0]["suggestion"])
    with pytest.raises(HTTPException):
        compose(rows, decisions)
