"""Authenticated conversation contracts using only invented catalogue rows."""

# ruff: noqa: F401,F811
from uuid import uuid4

import pytest
from app.opportunities.identity import legacy_key
from app.workbench.samples import catalogue, listing, seed
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_r1_correctness import THREAD, ask, post

Q = (
    "Find remote AI or backend internships paying at least "
    "₹25,000 a month and open to 2028 graduates in India."
)
FOLLOW = "Show the ones with unknown pay separately. Which roles actually mention Python?"
COMPARE = "Compare the first two matches and explain which one fits my projects better."
PREP = (
    "Prepare a CV for the second one and draft an enquiry about the start date. "
    "Don't send anything."
)
REDIS = "Where did you get that claim about my Redis experience?"
GAPS = "What’s still missing before I can apply?"
pytestmark = pytest.mark.integration


def test_opening(connected):
    rows = catalogue()
    connected.app.state.catalog = rows
    seed(connected)
    first = ask(connected, Q)
    second = ask(connected, FOLLOW)
    assert first["roleKeys"] and second["roleKeys"] == first["roleKeys"]
    assert len(second["groups"]["review"]) == 7
    assert "project" in ask(connected, COMPARE)["text"].lower()
    connected.app.state.catalog = rows[::-1]
    preview = ask(connected, PREP)
    assert preview["context"]["key"] == first["roleKeys"][1]
    assert preview["draft"] and "start date" in preview["draft"]["body"]
    assert "CV preview" in preview["text"]
    correction = ask(connected, REDIS)
    assert "Redis" in correction["text"] and "no confirmed" in correction["text"].lower()
    assert "Redis" in ask(connected, GAPS)["text"]


def test_filter_state(connected):
    connected.app.state.catalog = catalogue()
    seed(connected)
    assert len(ask(connected, Q)["roleKeys"]) == 4
    assert len(ask(connected, "Include unknown pay")["roleKeys"]) == 9
    assert len(ask(connected, "Undo that filter")["roleKeys"]) == 4


def test_retry(connected):
    snap = connected.get(ROOT).json()
    body = dict(
        text="Find backend internships",
        thread=THREAD,
        version=snap["version"],
        profileVersion=snap["profileVersion"],
        operation=str(uuid4()),
    )

    def send(**kw):
        return connected.post(ROOT + "/assistant", json={**body, **kw})

    one = send()
    assert one.is_success
    assert send().json() == one.json()
    assert send(text="My profile").status_code == 409
    assert len(connected.get(ROOT + "/assistant").json()["turns"]) == 1


@pytest.mark.parametrize(
    "change,counts",
    [
        ("", (4, 7, 8)),
        ("Include unknown pay", (9, 2, 8)),
        ("Require Python", (4, 7, 8)),
        ("Raise the minimum to ₹55,000 per month", (0, 4, 15)),
    ],
)
def test_parity(connected, change, counts):
    rows = catalogue()
    connected.app.state.catalog = rows
    seed(connected)
    answer = ask(connected, Q)
    if change:
        answer = ask(connected, change)
    filters = answer["filters"]
    assert filters["graduate"] == 2028 and filters["country"] == "India"
    assert filters["mode"] == "remote" and set(filters["roles"]) == {"ai", "backend"}
    result = post(connected, "ranking", spec=filters)
    assert tuple(answer["totals"][g] for g in ("matches", "review", "excluded")) == counts
    if max(counts) > 10:
        extra = ask(connected, "Next page")
        assert extra["filters"] == filters
        expected = post(connected, "ranking", spec=filters, page=2)
        for group in result:
            result[group].extend(expected[group])
            answer["groups"][group].extend(extra["groups"][group])
    for group, n in zip(("matches", "review", "excluded"), counts, strict=True):
        actual = answer["groups"][group]
        assert len(actual) == n
        assert [(x["key"], x["reasons"]) for x in actual] == [
            (x["key"], x["reasons"]) for x in result[group]
        ]
    mapped = {x["company"]: x for r in answer["groups"].values() for x in r}
    for name, code in [
        ("annual", "pay.incomparable"),
        ("award", "pay.incomparable"),
        ("US", "country"),
        ("closed", "closed"),
    ]:
        assert code in mapped["Example " + name]["codes"]
    if change == "Require Python":
        assert filters["required"] == ["python"]


def test_evidence_and_reorder(connected):
    rows = catalogue()
    connected.app.state.catalog = rows
    seed(connected)
    first = ask(connected, Q)
    url = ROOT + "/assistant/evidence"
    ref = dict(turn=first["id"], key=first["roleKeys"][1])
    assert connected.get(url, params=ref).json()["company"] == "Example monthly"
    assert connected.get(url, params={**ref, "key": "unknown"}).status_code == 404
    rows.reverse()
    assert ask(connected, PREP)["draft"]["company"] == "Example monthly"
    rows[-1]["description"] = "Different"
    assert connected.get(url, params=ref).status_code == 409
    assert "changed" in ask(connected, PREP)["text"]
    rows.pop()
    assert "unavailable" in ask(connected, PREP)["text"]


def test_company_and_route(connected):
    rows = [listing(i) for i in range(3)]
    connected.app.state.catalog = rows
    ordered = ask(connected, Q)["roleKeys"]
    rows.sort(key=lambda j: ordered.index(legacy_key(j)))
    rows[1]["company"] = rows[0]["company"]
    rows[1]["route"] = "portal_only"
    ask(connected, Q)
    blocked = ask(connected, "Draft an enquiry for the second role")
    assert not blocked["draft"] and "portal" in blocked["text"]
    assert ask(connected, "Draft for the second company")["draft"]["company"] == rows[2]["company"]
    assert "Which" in ask(connected, "Prepare a CV for the first or second")["text"]
    assert "Which" in ask(connected, "Find onsite and remote Python internships")["text"]
    assert not ask(connected, "Draft for the second company", thread="separate-thread-01")["draft"]


def test_empty_and_filter_boundaries(connected):
    connected.app.state.catalog = catalogue()
    seed(connected)
    assert not ask(connected, Q.replace("25,000", "55,000"))["roleKeys"]
    assert not ask(connected, "Only remote ones")["roleKeys"]
    assert "Which" in ask(connected, COMPARE)["text"]
    assert len(ask(connected, "Reset filters")["roleKeys"]) > 0
    page = ask(connected, "Find top 2 remote AI or backend internships")
    next_page = ask(connected, "Next page")
    assert next_page["page"] == 2 and set(page["roleKeys"]).isdisjoint(next_page["roleKeys"])
    assert ask(connected, "Previous page")["roleKeys"] == page["roleKeys"]


def test_rollback(connected, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_AURORA_CONVERSATION", "0")
    connected.app.state.catalog = catalogue()
    seed(connected)
    assert len(ask(connected, Q)["roleKeys"]) == 4
    assert "CV preview" in ask(connected, "Prepare a CV for the second")["text"]
    assert not ask(connected, "Send this")["draft"]


def test_no_repeat_rank(connected, monkeypatch):
    from app.workbench import dialogue, planner

    connected.app.state.catalog = catalogue()
    seed(connected)
    ask(connected, Q)

    def never(*a, **kw):
        raise AssertionError("unexpected global work")

    monkeypatch.setattr(planner, "rank", never)
    monkeypatch.setattr(dialogue.Records, "__iter__", never)
    assert len(ask(connected, COMPARE)["rows"]) == 2
    assert ask(connected, PREP)["draft"]
