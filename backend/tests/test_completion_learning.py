"""Explicit, local-only relevance trials. No synthetic example enters a user's trial."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from app.opportunities.identity import legacy_key
from app.workbench.learning import Experiment, evaluate, feature, run
from app.workbench.ranking import Spec
from fastapi import HTTPException
from pydantic import ValidationError


def rows(n=100):
    return {
        str(i): dict(
            at=f"2026-12-01T00:{i // 60:02}:{i % 60:02}.000000+00:00",
            group=str(i),
            keyword=float(i % 2),
            bm25=float(1 - i % 2),
            label=1 - i % 2,
        )
        for i in range(n)
    }


def test_temporal_holdout_kept_out_of_fit():
    samples = rows()
    before = evaluate(samples)
    assert before["weight"] == 0 and before["baseline"] == 1 and before["held_out_error"] == 0
    assert before["train"] == 80 and before["test"] == 20 and not before["applied"]
    for i in range(80, 100):
        samples[str(i)]["label"] = i % 2
    after = evaluate(samples)
    assert after["weight"] == 0 and after["baseline"] == 0 and after["held_out_error"] == 1
    assert not after["applied"]


@pytest.mark.parametrize("reason", ["minimum", "time", "train", "test", "company"])
def test_fail_closed(reason):
    samples = rows(99 if reason == "minimum" else 100)
    if reason == "time":
        samples["80"]["at"] = samples["79"]["at"]
    if reason == "train" or reason == "test":
        for i in range(80) if reason == "train" else range(80, 100):
            samples[str(i)]["label"] = 0
    if reason == "company":
        samples["90"]["group"] = "11"
    assert evaluate(samples) == dict(count=len(samples), applied=False, held=reason)


def test_no_implicit_training_or_client_features():
    for fields in [
        dict(),
        dict(consent=False),
        dict(consent=True, keyword=1),
        dict(consent=True, label=True),
        dict(consent=True, action="label", value=1, key="x", spec={}),
    ]:
        with pytest.raises(ValidationError):
            Experiment.model_validate(dict(version=1, **fields))
    with pytest.raises(HTTPException) as err:
        run(
            SimpleNamespace(state=SimpleNamespace(personal=False)),
            Experiment(version=1, action="evaluate", consent=True),
        )
    assert err.value.status_code == 403


def test_only_manual_eligible_matches_are_sampled():
    now = datetime.now(UTC)
    job = dict(
        company="Example",
        title="Backend intern",
        application_url="https://example.invalid/backend",
        observed_at=now.isoformat(),
        source="manual",
        closed=False,
        stale=False,
    )
    key = legacy_key(job)
    spec = Spec(preferred=["Backend"], unknowns="include")
    pair = feature([job], spec, key, None, now)
    assert set(pair) == {"group", "keyword", "bm25"}
    assert pair["keyword"] == pair["bm25"] == 1
    assert "Example" not in str(pair)
    for extra in [
        dict(closed=True),
        dict(stale=True),
        dict(source="freehire"),
        dict(is_fixture=True),
    ]:
        with pytest.raises(HTTPException):
            feature([{**job, **extra}], spec, key, None, now)
    for invalid in [Spec(), Spec(required=["cobol"]), Spec(exclude=["Example"])]:
        with pytest.raises(HTTPException):
            feature([job], invalid, key, None, now)
