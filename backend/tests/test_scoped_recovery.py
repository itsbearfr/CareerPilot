"""Recovery across adapter instances, with synthetic transports and grants only."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from app.workbench.calendar_adapter import GoogleCalendar
from app.workbench.exports import PrivateObjects, read
from fastapi import HTTPException
from test_candidate_profiles import browser_db, client, db, profiles  # noqa: F401
from test_completion_objects import setup  # noqa: F401

NOW = datetime(2027, 1, 11, tzinfo=UTC)


def reopen(store):
    return PrivateObjects(
        store.client, store.bucket, store.owner, store.expires, store.authorize, store.now
    )


def test_reopen_and_verify_one_version(setup):  # noqa: F811
    store, entry, state, root = setup
    receipt = store.backup(root, entry, "pdf")
    fresh = reopen(store)
    with pytest.raises(HTTPException):
        fresh.backup(root, entry, "pdf")
    assert state["calls"] == ["put", "get"]
    assert fresh.receipt(root, entry, "pdf") == receipt
    fresh.remove_copy(root, entry, "pdf", receipt)
    assert read(root, entry, "pdf") == b"example"
    assert state["calls"] == ["put", "get", "get", "delete"]
    with pytest.raises(HTTPException):
        reopen(store).remove_copy(root, entry, "pdf", receipt)


@pytest.mark.parametrize("delete", [True, False])
def test_ambiguous_storage_is_held_after_restart(setup, delete):  # noqa: F811
    store, entry, state, root = setup
    if delete:
        receipt = store.backup(root, entry, "pdf")
        state["lose"] = True
        with pytest.raises(HTTPException):
            store.remove_copy(root, entry, "pdf", receipt)
    else:
        original = store.client.put_object

        def lost(**kwargs):
            original(**kwargs)
            raise TimeoutError

        store.client.put_object = lost
        with pytest.raises(HTTPException):
            store.backup(root, entry, "pdf")
    calls = state["calls"].copy()
    with pytest.raises(HTTPException) as error:
        reopen(store).backup(root, entry, "pdf")
    assert error.value.detail == "private_object_held"
    with pytest.raises(HTTPException):
        reopen(store).receipt(root, entry, "pdf")
    assert state["calls"] == calls


def test_two_storage_claimants(setup):  # noqa: F811
    store, entry, state, root = setup
    gate = Barrier(2)

    def attempt(_):
        fresh = reopen(store)
        gate.wait(timeout=5)
        try:
            fresh.backup(root, entry, "pdf")
            return True
        except HTTPException as error:
            assert error.detail == "private_object_held"
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(attempt, range(2))) == 1
    assert state["calls"] == ["put", "get"]


@pytest.mark.integration
def test_calendar_recovery(profiles):  # noqa: F811
    item = dict(
        id="slot", revision=1, title="Interview", state="due", date="2027-01-12", kind="deadline"
    )
    calls = []
    allowed = True

    def recorder(uid, rev, body):
        calls.append((uid, rev))
        if rev == 3:
            raise TimeoutError
        return uid

    def sync(rev, day):
        return GoogleCalendar("fake", "private", True).sync_durable(
            profiles.sessions,
            dict(item, revision=rev, date=day),
            NOW,
            grant=lambda *a: allowed,
            recording=recorder,
        )

    first = sync(1, "2027-01-12")
    profiles.sessions.kw["bind"].dispose()
    assert first == sync(1, "2027-01-12")
    with pytest.raises(HTTPException):
        sync(1, "2027-01-16")
    assert sync(2, "2027-01-13")["id"] == first["id"]
    allowed = False
    with pytest.raises(HTTPException):
        sync(3, "2027-01-14")
    allowed = True
    with pytest.raises(HTTPException):
        sync(3, "2027-01-14")
    profiles.sessions.kw["bind"].dispose()
    for rev in [3, 4]:
        with pytest.raises(HTTPException):
            sync(rev, "2027-01-14")
    assert [r for _, r in calls] == [1, 2, 3]


@pytest.mark.integration
def test_settings_use_only_scoped_snapshot(profiles):  # noqa: F811
    with client(profiles) as c:
        url = "/api/v2/readiness"
        initial = c.get(url).json()
        assert initial["connections"]["gmail_read"] == "disconnected"
        from app.integrations.gmail_readonly_oauth import SCOPES
        from app.profiles.connections import GrantInfo

        expires = datetime.now(UTC) + timedelta(minutes=5)
        grants = {"gmail_read": GrantInfo("operator", frozenset(SCOPES), expires)}
        c.app.state.connection_status = lambda owner: grants
        current = c.get(url).json()
        assert current["connections"]["gmail_read"] == "available"
        assert current["connections"]["gmail_compose"] == "disconnected"
        assert current["gmail_connected"] and not current["campaign_authorized"]
        grants["gmail_compose"] = grants["gmail_read"]
        assert c.get(url).json()["connections"]["gmail_compose"] == "insufficient_scope"
        grants["gmail_read"] = GrantInfo("operator", frozenset(SCOPES), NOW - timedelta(days=3650))
        assert c.get(url).json()["connections"]["gmail_read"] == "expired"
        grants["gmail_read"] = GrantInfo("other", frozenset(SCOPES), expires)
        assert c.get(url).json()["connections"]["gmail_read"] == "disconnected"
        grants.clear()
        assert not c.get(url).json()["gmail_connected"]

        def unavailable(owner):
            raise ValueError("private-canary")

        c.app.state.connection_status = unavailable
        denied = c.get(url)
        assert "private-canary" not in denied.text
        assert set(denied.json()["connections"].values()) == {"unavailable"}


def test_frozen_sets_do_not_drift():
    from hashlib import sha256
    from pathlib import Path

    base = Path(__file__).resolve().parents[2] / "evaluation"
    # These are frozen synthetic/author labels. A new cohort must use its own path.
    for name, expected in {
        "r5_cases": "bd9c41deb703c4ecbb39a6b183af35b9429112f7a6a248667b7ed0bd3bb6fd72",
        "intelligence_cases": "f58c0b8e0569b9e7ee0d5dea5d3ea092e4d9b9878fa61ce9ec8ebaab00f85e8a",
        "r6_cases": "43433ad56fc607f8ddc634108b0597766d5cda1efd82f2e221258d6ebb8631a4",
    }.items():
        assert sha256((base / (name + ".json")).read_bytes()).hexdigest() == expected


def test_label_identity_and_consent():
    from app.workbench.constraints import POLICY
    from app.workbench.learning import Experiment, trial_report
    from pydantic import ValidationError
    from test_completion_learning import rows

    for flags in [dict(consent="yes", value=1), dict(consent=True, value=True)]:
        with pytest.raises(ValidationError):
            Experiment(version=1, action="label", key="one", profileVersion=1, spec={}, **flags)
    data = rows()
    assert trial_report(data)["held"] == "provenance"
    for row in data.values():
        row["provenance"] = {"origin": "personal_manual_v1", "policy": POLICY, "revision": 3}
    report = trial_report(data)
    assert report["train"] == 80 and report["test"] == 20
    assert report["independent_review"] is False and report["applied"] is False
    assert report["trainThrough"] < report["testFrom"]
    assert trial_report(dict(reversed(data.items()))) == report
    data["10"]["provenance"]["policy"] = "older"
    assert trial_report(data)["held"] == "provenance"


def test_contact_holds_cannot_enter_private_trial():
    from app.opportunities.identity import legacy_key
    from app.workbench.learning import feature
    from app.workbench.ranking import Spec

    job = dict(
        company="Example",
        title="Backend intern",
        application_url="https://example.invalid/1",
        observed_at=NOW.isoformat(),
        source="manual",
        closed=False,
        stale=False,
    )
    spec = Spec(preferred=["Backend"], unknowns="include")
    key = legacy_key(job)
    assert feature([job], spec, key, None, NOW, contacts={})["keyword"] == 1
    with pytest.raises(HTTPException):
        feature([job], spec, key, None, NOW, contacts={"companies": {"example": {"opt_out": True}}})


def test_search_identity_and_request_local_evidence():
    from types import SimpleNamespace

    from app.opportunities.identity import identify
    from app.workbench.ranking import Spec, rank
    from app.workbench.samples import listing

    jobs = [listing(4, source=None), listing(3), listing(3, title="Last version")]
    fields = []
    for skill in ["Python", "SQL"]:
        refs = {}
        ranked = rank(
            jobs, Spec(), [SimpleNamespace(kind="skill", value=skill)], NOW, references=refs
        )
        assert len(ranked["matches"]) == len(refs) == 2
        for row in ranked["matches"]:
            job, index = refs[row["key"]]
            assert identify(job).canonical_id == row["canonicalId"]
            assert row["matched"] == [skill]
            assert index in {0, 2}
        fields.append([r["canonicalId"] for r in ranked["matches"]])
    assert fields[0] == fields[1]
