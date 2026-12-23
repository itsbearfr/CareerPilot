"""Read-only summaries retain the same identity, time windows and exclusion rules."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from app.opportunities.projections import project_catalog
from app.workbench import reporting

NOW = datetime(2027, 1, 2, tzinfo=UTC)


def listing(key, **kwargs):
    return dict(
        company="Example",
        title="Python intern",
        application_url=f"https://jobs.invalid/{key}",
        **kwargs,
    )


def test_read_only_projection_copies_writable_paths(monkeypatch):
    from app.browser import routing

    monkeypatch.setattr(routing, "for_job", lambda j: {"eligibility_conflicts": ["test"]})
    rows = [
        listing(
            1,
            matching=[dict(alignment_score=77, categories={})],
            extra={"notes": ["unknown field"]},
        )
    ]
    original = deepcopy(rows)
    normal = project_catalog(rows)
    read = project_catalog(rows, read_only=True)
    assert read == normal and read[0]["eligibility"] == "ineligible"
    assert read[0]["extra"] is rows[0]["extra"]
    assert read[0]["matching"][0] is not rows[0]["matching"][0]
    normal[0]["extra"]["notes"].clear()
    read[0]["matching"][0]["application_policy"].clear()
    assert rows == original


@pytest.mark.parametrize("simulation", [True, False])
def test_summary_preserves_detail_totals(simulation):
    from collections import Counter

    from app.workbench.insights import instant
    from app.workbench.reporting import catalogue_events

    start = NOW - timedelta(days=1)
    jobs = [
        listing(
            1, observed_at=start.isoformat(), eligibility="eligible", evaluated_at=NOW.isoformat()
        ),
        listing(1, observed_at=NOW.isoformat(), eligibility="ineligible"),
        listing(2, observed_at="undated", eligibility="ineligible"),
        listing(3, observed_at=NOW.isoformat(), is_fixture=True),
        listing(4, observed_at=NOW.isoformat(), synthetic=True),
        listing(5, observed_at=NOW.isoformat(), board="synthetic"),
        listing(6, observed_at="2027-01-02T05:30:00+05:30"),
        listing(7, observed_at="2027-01-02T00:00:01Z"),
    ]
    index = {}
    missing = Counter()
    events = list(catalogue_events(jobs, simulation, index, missing))
    assert len(index) == (7 if simulation else 4)
    assert missing["evaluation unavailable"] == (5 if simulation else 2)
    detail = [dict(id=key, kind=kind, at=at) for kind, key, at, _ in events]
    counts = Counter((kind, instant(at)) for kind, key, at, _ in events if instant(at))
    for left, right in [(start, NOW), (NOW, NOW + timedelta(days=1))]:
        rows = reporting.summarize(detail, left, right, NOW, "partial")
        summary = reporting.summarize([], left, right, NOW, "partial", catalogue_counts=counts)
        assert reporting.brief(rows) == reporting.brief(summary)
        assert summary["counts"]["threads"] is None
        assert summary["counts"]["discoveries"] == (4 if simulation and left == NOW else 1)
