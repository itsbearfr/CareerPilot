from datetime import datetime, timedelta

import pytest
from app.workbench.insights import outcomes

START = datetime.fromisoformat("2027-01-01T00:00+05:30")
END = datetime.fromisoformat("2027-02-01T00:00+05:30")


def test_legacy_period_only():
    rows = [
        dict(id=n, thread="A", related=True, kind=kind, at=at)
        for n, (kind, at) in enumerate([("enquiry", START), ("human", END)])
    ]
    assert outcomes(rows, START, END)["median_hours"] is None


def event(key, kind, at, thread="a"):
    return dict(
        id=key,
        kind=kind,
        at=at.isoformat(),
        thread=thread,
        company="example",
        role="backend",
        resume="unknown",
        source="manual",
        strategy="unknown",
    )


def test_clock_and_outside():
    from app.workbench.reporting import summarize

    then = START + timedelta(days=3, hours=10)
    rows = [
        event("1", "originals", then),
        event("2", "followups", then + timedelta(days=4)),
        event("3", "human", then + timedelta(hours=99)),
        event("4", "originals", START, "b"),
        event("5", "human", END, "b"),
    ]
    result = summarize(rows, START, END, END + timedelta(days=1), "complete")
    assert result["counts"]["human"] == 1 and result["counts"]["originals"] == 2
    assert result["cohort"]["responders"] == 2 and result["cohort"]["hours"] == [99, 744]
    assert result["periodHours"] == 99 and result["periodHours"] != 3
    assert summarize(rows, START, END, END, "stale")["cohort"]["rate"] is None
    assert summarize([], START, END, END, "complete")["cohort"]["rate"] is None


@pytest.mark.parametrize("state", ["partial", "unavailable", "stale"])
def test_unknown(state):
    from app.workbench.reporting import summarize

    out = summarize([event("1", "originals", START)], START, END, END, state)
    assert out["counts"]["human"] is None and out["cohort"]["rate"] is None


def test_zero_and_dedup():
    from app.workbench.reporting import summarize

    sent = event("1", "originals", START)
    out = summarize([sent, sent, event("3", "originals", END)], START, END, END, "complete")
    assert out["counts"]["originals"] == 1 and out["cohort"]["rate"] == 0


def test_threads_in_period_and_cohort_after_window():
    from app.workbench.reporting import summarize, window

    assert window(END, "Asia/Kolkata", "2027-01-01", "2027-02-01") == (START, END)
    rows = [
        event("prev", "human", START - timedelta(hours=1)),
        event("h1", "human", START),
        event("h1", "human", START),
        event("h2", "human", START + timedelta(minutes=1)),
        event("app", "submissions", START, "b"),
        event("o", "offers", END, "b"),
        event("i", "interviews", END + timedelta(hours=1), "b"),
    ]
    r = summarize(rows, START, END, END, "complete")
    assert r["counts"]["human"] == 2 and r["counts"]["threads"] == 1
    assert r["counts"]["offers"] == 0 and r["applications"] == dict(
        submitted=1, interviews=0, offers=1
    )
    assert [v["id"] for v in r["late"]] == ["o"]


def test_disabled_weekly(monkeypatch):
    from app.workbench.occurrences import supports

    monkeypatch.setenv("CAREERPILOT_AGENDA", "1")
    monkeypatch.delenv("CAREERPILOT_REPORTS", raising=False)
    assert not supports("analytics")
    monkeypatch.setenv("CAREERPILOT_REPORTS", "1")
    assert supports("analytics")
