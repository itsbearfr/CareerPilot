from copy import deepcopy

from app.campaigns.company_discovery import project_companies


def job(**updates):
    return {
        "source": "lever",
        "board": "sample",
        "external_id": "one",
        "company": "Sample AI",
        "title": "AI Engineering Intern",
        "location": "Jaipur, India",
        "is_fixture": False,
        "discovered_at": "2026-12-12T10:00:00Z",
        "application_url": "https://jobs.lever.co/sample/one",
        **updates,
    }


def report(*jobs, status="succeeded"):
    return {"results": [{"source": "sample-board", "status": status, "jobs": list(jobs)}]}


def test_automatic_projection_is_idempotent_without_company_fact_invention():
    rows, result = project_companies([], report(job()))
    assert result["added"] == 1
    item = rows[0]
    assert item["location"] is None and item["startup"] is None and item["funding_stage"] is None
    assert item["official_website"] is None and item["product"] is None
    assert not item["contact_verified"] and not item["execution_ready"]
    assert next(iter(item["discovery_evidence"].values()))["job_location"] == "Jaipur, India"
    replay, replay_result = project_companies(rows, report(job()))
    assert replay == rows and replay_result["added"] == replay_result["updated"] == 0


def test_manual_facts_survive_provider_only_record_and_company_case_variants():
    manual = {
        "name": "Sample AI",
        "location": "Verified HQ",
        "startup": True,
        "source_url": "https://sample.invalid/about",
        "contact_verified": True,
        "execution_limitation": "Known hold",
        "funding_stage": "verified seed",
    }
    before = deepcopy(manual)
    rows, result = project_companies(
        [manual],
        report(
            job(
                source="freehire",
                company="  SAMPLE AI ",
                application_url="https://freehire.me/jobs/one",
            )
        ),
    )
    assert result["added"] == 0 and result["updated"] == 1
    assert all(rows[0][k] == v for k, v in before.items()) and manual == before
    evidence = next(iter(rows[0]["discovery_evidence"].values()))
    assert evidence["original_employer_verification_required"]
    assert evidence["provenance"] == "provider_only_research_lead"


def test_freehire_lead_not_presented_as_verified_employer_vacancy():
    rows, _ = project_companies(
        [], report(job(source="freehire", application_url="https://freehire.me/jobs/one"))
    )
    assert rows[0]["original_employer_verification_required"]
    assert "unverified" in rows[0]["vacancy_status"]
    assert not rows[0]["contact_verified"]


def test_sources_failures_and_nonrelevant_records_cannot_grow_registry():
    for raw in [
        job(is_fixture=True),
        job(title="Accountant"),
        job(source="github_tracker"),
        job(application_url="https://evil.invalid/one"),
        job(company="bad\nname"),
        job(discovered_at="2026-12-12T10:00:00"),
    ]:
        assert project_companies([], report(raw))[0] == []
    for status in ["failed", "inactive", "denied"]:
        assert project_companies([], report(job(), status=status))[0] == []


def test_new_provider_evidence_preserves_all_company_records_and_first_observation():
    rows, _ = project_companies([], report(job()))
    later = job(discovered_at="2026-12-13T10:00:00Z")
    next_rows, result = project_companies(rows, report(later, job(external_id="two")))
    assert len(next_rows) == 1 and result["added"] == 0 and result["updated"] == 1
    assert len(next_rows[0]["discovery_evidence"]) == 2
    first = next(
        v for v in next_rows[0]["discovery_evidence"].values() if v["external_id"] == "one"
    )
    assert first["first_observed_at"] == "2026-12-12T10:00:00+00:00"
    assert first["observed_at"] == "2026-12-13T10:00:00+00:00"
    assert project_companies(next_rows, report(status="failed"))[0] == next_rows
