"""Safety and scope invariants for isolated R10 review items."""

from datetime import timedelta

import pytest
from app.workbench import automation_results, projection, review
from test_r10_builder import NOW


@pytest.mark.parametrize("delta,excluded", [(-1, False), (0, True), (1, True)])
def test_contact_boundary(delta, excluded):
    cutoff = NOW - timedelta(days=30)
    entry = {
        "from": cutoff.isoformat(),
        "until": NOW.isoformat(),
        "complete": True,
        "events": [
            dict(
                kind="verified_sent",
                company="old",
                at=(cutoff + timedelta(seconds=delta)).isoformat(),
            )
        ],
    }
    ledger = dict(aliases={"old": "new"}, companies={"new": entry})
    company, group, _ = projection.company_gate(ledger, "old", NOW, cutoff)
    assert company == "new" and group == ("excluded" if excluded else None)


@pytest.mark.parametrize("kind", ["preview", "unsent", "approval"])
def test_partial_history(kind):
    cutoff = NOW - timedelta(days=30)
    entry = {
        "from": cutoff.isoformat(),
        "until": NOW.isoformat(),
        "complete": False,
        "events": [dict(kind=kind, company="lab", at=NOW.isoformat())],
    }
    ledger = dict(companies={"lab": entry})
    assert projection.company_gate(ledger, "lab", NOW, cutoff)[1] == "held"
    entry["complete"] = True
    assert projection.company_gate(ledger, "lab", NOW, cutoff)[1] is None


@pytest.mark.parametrize(
    "key", ["approval", "recipient", "operation", "document", "owner", "action"]
)
def test_narrow_editor(key):
    body = dict(subject="Question", body="Hello", key="e" * 64, revision=1)
    with pytest.raises(ValueError):
        automation_results.Edit(**body, **{key: "forbidden"})


def test_no_approval_inheritance():
    item = dict(
        key="sim",
        operationId="old",
        approval="old",
        approvedUntil="old",
        packageHash="old",
        rawHash="old",
    )
    records = {}
    review.store_review(records, item, 1)
    assert records == {"sim": {"key": "sim", "revision": 2}}


def test_unsupported_outreach_and_changing_scope():
    from app.workbench.recipe import propose
    from test_r10_builder import MAIN

    for clause in (" Email them.", " Exclude backend.", " Only AI.", " Ignore India."):
        assert not propose(MAIN + clause)["rule"]
