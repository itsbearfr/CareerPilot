"""Calendar contract. No private source or real provider."""

from datetime import UTC, datetime

import pytest
from app.workbench import insights

NOW = datetime(2027, 1, 11, 8, tzinfo=UTC)


def test_original_time_identity_and_missing_date_support():
    a = insights.Reminder(version=1, kind="interview", title="Round 1", excerpt="2027-01-11T10:30Z")
    b = a.model_copy(update=dict(excerpt="2027-01-11T20:00Z"))
    assert insights.event(a)["id"] != insights.event(b)["id"]
    assert insights.event(a.model_copy(update=dict(excerpt="2027-01-11")))["at"] is None
    assert "SEQUENCE:" not in insights.ical([insights.event(a)], NOW)


def test_explicit_round_move():
    from app.workbench import agenda

    data = {}

    def receive(n, when, r=1, change="confirmed"):
        return agenda.receive(
            data,
            "trusted",
            str(n),
            f"2027-01-0{n}T01:00Z",
            f"Interview round {r} {change} {when}",
            role="role",
        )

    key = receive(1, "2027-01-11T10:30Z")
    assert receive(2, "2027-01-11T20:00Z", change="rescheduled") == key
    receive(1, "2027-01-11T10:30Z")
    other = receive(3, "2027-01-13T11:00Z", 2)
    assert key != other
    assert data["agenda"][key]["at"] == "2027-01-11T20:00:00+00:00"
    receive(4, "", change="cancelled")
    assert (
        data["agenda"][key]["state"] == "cancelled"
        and data["agenda"][other]["state"] == "confirmed"
    )
    assert len(data["agenda"][key]["history"]) == 2


@pytest.mark.parametrize(
    "value,zone",
    [
        ("Friday at 3", ""),
        ("2027-11-07T01:30", "America/New_York"),
        ("2027-03-14T02:30", "America/New_York"),
        ("2027-01-11T12:00", ""),
    ],
)
def test_unresolved_times(value, zone):
    from app.workbench.agenda import parse_time

    assert parse_time(value, zone, "interview")["precision"] == "unknown"


def test_export_and_recording_adapter():
    from app.workbench.agenda import export
    from app.workbench.calendar_adapter import GoogleCalendar
    from fastapi import HTTPException

    item = dict(
        id="test",
        revision=1,
        title="Résumé, " + ("é" * 42) + ";\nLine",
        state="due",
        date="2027-01-11",
        kind="deadline",
        body="Secret",
        role="no",
    )

    def parse(v):
        raw = export(v, NOW)
        assert "Secret" not in raw and all(len(s.encode()) <= 75 for s in raw.split("\r\n"))
        return dict(s.split(":", 1) for s in raw.replace("\r\n ", "").split("\r\n") if s)

    event = parse(item)
    assert event["DTSTART;VALUE=DATE"] == "20270111" and event["SEQUENCE"] == "1"
    assert event["SUMMARY"] == "Résumé\\, " + ("é" * 42) + "\\;\\nLine"
    calls = []
    book = {}

    def write(uid, rev, payload):
        calls.append((uid, rev))
        return uid

    def sync(adapter, entry, allowed=True):
        return adapter.sync(
            book,
            entry,
            NOW,
            grant=lambda *args: allowed and args[-1] == "calendar.events.owned",
            recording=write,
        )

    with pytest.raises(HTTPException):
        sync(GoogleCalendar("fake", "one"), item)
    a = GoogleCalendar("fake", "one", True)
    sync(a, item)
    sync(a, item)
    cancel = dict(item, state="cancelled", revision=2)
    sync(a, cancel)
    sync(a, item)
    with pytest.raises(HTTPException):
        sync(a, cancel, False)
    assert (
        len(calls) == 2
        and len(book) == 1
        and parse(cancel)["STATUS"] == "CANCELLED"
        and parse(cancel)["UID"] == event["UID"]
    )
    assert parse(dict(item, title="https://study.invalid/secret"))["SUMMARY"] == "Deadline"


def test_proposal_does_not_accept():
    from app.workbench.agenda import export, receive
    from fastapi import HTTPException

    local = {}
    key = receive(local, "a", "1", NOW.isoformat(), "Interview invitation 2027-01-11T20:00Z")
    item = local["agenda"][key]
    assert item["state"] == "invitation"
    with pytest.raises(HTTPException):
        export(item, NOW)
