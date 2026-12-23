"""CSV follows the same validated batch and immutable preview as manual ingestion."""

# ruff: noqa: F401,F811
import pytest
from app.workbench.common import clock
from app.workbench.discovery import ingest
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

HEADER = "company,title,application_url"
ROW = 'Example,"Backend, intern",https://roles.invalid/1'


def test_csv_rfc4180_and_deduplication():
    from app.workbench.csv_import import parse

    batch, errors = parse(
        "\ufeff"
        + HEADER
        + ",description,amount,period,currency,graduates,required_skills,work_mode\r\n"
        + ROW
        + ',"First\nsecond",25000,month,INR,2027|2028,Python|SQL,remote\r\n',
        "university",
        "campus",
    )
    assert not errors
    job = batch.jobs[0]
    assert job.title == "Backend, intern" and job.description == "First\nsecond"
    assert job.graduates == [2027, 2028] and job.amount == 25000
    assert job.route == "manual" and job.required_skills == ["Python", "SQL"]
    work = {}
    for _ in range(2):
        ingest(work, batch, clock())
    assert len(work["notices"]) == len(work["vacancies"]) == 1


@pytest.mark.parametrize(
    "source",
    [
        "",
        HEADER,
        HEADER + ",title\n" + ROW + ",extra",
        HEADER + ",route\n" + ROW + ",invited_email",
        HEADER + "\n" + ROW + "\n" + ROW,
        HEADER + "\n" + ROW + "\nsecret@example.invalid,incomplete",
        HEADER + "\n" + ROW.replace("https://roles.invalid/1", "http://localhost"),
        HEADER + "\n" + ROW.replace("Example", "=HYPERLINK()"),
        HEADER + "\n" + ROW + ",extra",
        HEADER + "\n" + ROW + ",\x00",
        HEADER + "\n" + ROW.replace('intern"', "intern"),
        HEADER + ",period\n" + ROW + ",week",
        HEADER + ",amount\n" + ROW + ",25000",
        HEADER + "\n" + ROW + "\n" * 2 + "X" * 65536,
        HEADER + "\n" + "\n".join(ROW[:-1] + str(i) for i in range(51)),
    ],
)
def test_invalid_batch_has_no_writeable_subset(source):
    from app.workbench.csv_import import parse

    batch, errors = parse(source, "manual", "review")
    assert batch is None and errors and "secret@" not in str(errors)


@pytest.mark.integration
def test_connected_csv_preview_and_replay(connected):
    c = connected
    src = ROOT + "/sources"
    version = c.get(ROOT).json()["version"]
    prior = c.get(src).json()
    payload = dict(version=version, source="manual", board="campus", text=HEADER + "\n" + ROW)

    def preview():
        r = c.post(src + "/csv", json=payload)
        assert r.is_success, r.status_code
        return r.json()

    bad = c.post(
        src + "/csv", json=dict(payload, text=payload["text"] + "\nprivate@bad.invalid,short")
    )
    assert bad.json()["errors"][0]["line"] == 3 and "private@" not in bad.text
    draft = preview()
    assert c.get(src).json() == prior and not draft["preview"][0]["possibleDuplicate"]
    args = dict(version=version, confirm=draft["fingerprint"], batch=draft["batch"])
    assert (
        c.post(src, json=dict(args, batch={**draft["batch"], "board": "other"})).status_code == 409
    )
    assert c.post(src, json=args).is_success
    assert c.post(src, json=args).status_code == 409
    payload.update(version=c.get(ROOT).json()["version"])
    second = preview()
    assert second["preview"][0]["possibleDuplicate"]
    assert c.post(
        src,
        json=dict(version=payload["version"], batch=second["batch"], confirm=second["fingerprint"]),
    ).is_success
    assert len(c.get(src).json()["notices"]) == len(prior["notices"]) + 1
