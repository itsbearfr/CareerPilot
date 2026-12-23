"""R10 uses an additive contract so old simulations remain readable."""

# ruff: noqa: F401,F811
from datetime import UTC, datetime

import pytest
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

MAIN = (
    "Every weekday at 8 AM India time, find remote AI and backend internships "
    "open to students in India graduating in 2028. Require at least ₹25,000 per "
    "month. Exclude companies I contacted in the last 30 days. Prepare drafts for "
    "my best five matches and let me review them."
)
PATH = ROOT + "/automations"
NOW = datetime(2027, 1, 8, 2, 29, tzinfo=UTC)


def test_legacy_behavior():
    from app.workbench.rules import compile_request

    rule = compile_request(MAIN)
    assert rule.steps == ["find", "draft"] and rule.spec.lookback == 30
    with pytest.raises(ValueError):
        compile_request("Make that Tuesday and Thursday at 9:30 and only three drafts")


@pytest.mark.integration
def test_draft_choice(connected, monkeypatch):
    c = connected
    monkeypatch.setenv("CAREERPILOT_AUTOMATIONS", "1")
    res = c.post(PATH, json=dict(action="compile", prompt=MAIN))
    assert res.status_code == 200
    proposal = res.json()
    assert "enquiry" in proposal["question"] and "CV" in proposal["question"]
    assert proposal["rule"]["steps"] == ["find"]


def plan():
    from app.workbench.recipe import parse

    return parse("Unsent enquiry drafts for review", parse(MAIN).model_dump())


def test_followups_and_paraphrase():
    from app.workbench.recipe import parse, upcoming

    p = plan()
    assert p.spec.roles == ["ai", "backend"] and p.spec.amount == 25000
    assert p.spec.mode == "remote" and p.spec.country == "India" and p.spec.graduate == 2028
    assert p.spec.lookback == 30 and p.steps == ["find", "draft"] and p.capacity == 5
    assert upcoming(p, NOW) == [f"2027-01-{day}T08:00:00+05:30" for day in ("08", "11", "12")]
    altered = parse("Make that Tuesday and Thursday at 9:30 and only three drafts", p.model_dump())
    assert altered == p.model_copy(
        update=dict(
            hour=9, minute=30, capacity=3, days=[1, 3], spec=p.spec.model_copy(update=dict(limit=3))
        )
    )
    assert parse("Change it to 4 PM", p.model_dump()) == p.model_copy(update=dict(hour=16))
    assert (
        parse(
            MAIN.replace("Every weekday at 8 AM India time", "Weekdays at 08:00 IST")
            .replace("and backend", "or backend")
            .replace("₹25,000", "INR 25k")
            .replace("best five", "top 5")
            .replace("Prepare drafts", "Create enquiry drafts")
        )
        == p
    )
    missing = parse(MAIN.replace("India time", ""))
    assert "zone" in missing.pending and parse("India time", missing.model_dump()) == parse(MAIN)
    assert parse("CV drafts", p.model_dump()).steps == ["find", "cv"]


@pytest.mark.parametrize(
    "suffix",
    [
        " Send them.",
        " and daily",
        " at 1 PM",
        " and onsite",
        " with JWT secrets",
        " then submit",
        " https://example.invalid",
        " or ₹250/month",
        " in London",
    ],
)
def test_reject_unsupported(suffix):
    from app.workbench.recipe import propose

    assert not propose(MAIN + suffix)["rule"]


@pytest.mark.integration
def test_versions(connected, monkeypatch):
    from app.workbench.samples import catalogue, seed

    c = connected

    def post(action, code=200, **kw):
        res = c.post(PATH, json=dict(action=action, **kw))
        assert res.status_code == code, res.text[:120]
        return res.json()

    monkeypatch.setenv("CAREERPILOT_AUTOMATIONS", "1")
    c.app.state.catalog = catalogue()
    c.app.state.automation_clock = lambda: NOW
    profile = seed(c)

    def ask(text, **kw):
        r = c.post(
            ROOT + "/assistant",
            json=dict(
                text=text,
                thread="thread-automation",
                version=c.get(ROOT).json()["version"],
                profileVersion=profile["version"],
                **kw,
            ),
        )
        assert r.status_code == 200, r.text[:120]
        return c.get(ROOT + "/assistant").json()["turns"][-1]

    first = ask(MAIN)
    assert first["automation"] == post("compile", prompt=MAIN)
    assert first["handoff"] == "automations"
    p = ask("Unsent enquiry drafts for review")["automation"]
    rule = p["rule"]
    assert rule == plan().model_dump()
    assert ask("From editor", automation=rule)["automation"] == p
    third = ask("Make that Tuesday and Thursday at 9:30 and only three drafts")
    assert third["automation"]["rule"]["days"] == [1, 3]
    for edit in [
        dict(owner="operator"),
        dict(steps=["find", "find"]),
        dict(steps=["send"]),
        dict(capacity=21),
        dict(zone="Bad/Zone"),
        dict(source="http://x.invalid"),
    ]:
        post("preview", 422, rule={**rule, **edit})
    post("preview", 409, rule=first["automation"]["rule"])
    result = post("preview", rule=rule)
    assert result["raw"] == dict(matches=4, review=7, excluded=8)
    assert result["counts"]["selected"] == 0 and result["counts"]["held"] == 4
    assert not c.get(ROOT + "/outreach").json()["items"]
    assert not c.get(ROOT + "/jobs").json()["jobs"]
    stamp = result["stamp"]
    post("save", 409, rule=dict(rule, hour=9), stamp=stamp)
    c.app.state.catalog.pop()
    post("save", 409, rule=rule, stamp=stamp)
    c.app.state.catalog = catalogue()
    saved = post("save", rule=rule, stamp=stamp)
    assert saved["status"] == "inactive" and c.get(PATH).json()["rules"] == [saved]
    post("save", 409, rule=rule, stamp=stamp)
    ident = dict(uid=saved["uid"], version=1)
    change = dict(rule=dict(rule, hour=9), name="New", **ident)
    token = post("preview", **change)["stamp"]
    other = post("preview", **change)["stamp"]
    post("save", stamp=token, **change)
    post("save", 409, stamp=other, **change)
    reset = dict(rule=rule, uid=saved["uid"], version=2, restore=1)
    restored = post("save", stamp=post("preview", **reset)["stamp"], **reset)
    assert [r["rule"]["hour"] for r in restored["versions"]] == [8, 9, 8]
    for i, (action, status) in enumerate(
        [("pause", "paused"), ("resume", "inactive"), ("cancel", "cancelled")], 3
    ):
        assert post(action, uid=saved["uid"], version=i)["status"] == status
    post("resume", 409, uid=saved["uid"], version=6)
    monkeypatch.setenv("CAREERPILOT_AUTOMATIONS", "0")
    assert c.get(PATH).status_code == 404 and c.get(ROOT + "/rules").status_code == 200
