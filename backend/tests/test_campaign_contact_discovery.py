from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from app.campaigns.contact_discovery import candidates


def inputs():
    now = datetime.now(UTC)
    job = {
        "company": "Example",
        "title": "GenAI Intern",
        "source": "lever",
        "resume_family": "ai",
        "location": "India",
        "observed_at": now.isoformat(),
        "description": "Develop Python solutions. Apply at careers@example.com.",
        "application_url": "https://jobs.lever.co/example/123/apply",
        "matching": [{"categories": {"explicit_hard_failures": []}}],
    }
    cfg = {
        "campaign_id": "synthetic",
        "approved_facts": {
            "name": "Synthetic Student",
            "degree": "Computer Science student",
            "availability_summer": "May 2027",
            "availability_remote": "25 hours/week",
        },
        "profile": {"candidate": {"skills": {"status": "verified", "value": ["Python"]}}},
        "outreach_package": {"account": "synthetic@example.invalid"},
    }
    return now, job, cfg


def test_official_invited_contact_has_exact_facts_and_no_attachment():
    now, job, cfg = inputs()
    result = candidates([job, deepcopy(job)], cfg, now=now)
    assert len(result) == 1
    assert result[0]["contact"]["recipient"] == "careers@example.com"
    assert "Python" in result[0]["package"]["body"]
    assert "25 hours/week" in result[0]["package"]["body"]
    assert "attachments" not in result[0]["package"]


@pytest.mark.parametrize(
    "change", ["aggregator", "stale", "mismatch", "not_invited", "conflict", "unverified_skills"]
)
def test_contact_discovery_rejects_missing_authority(change):
    now, job, cfg = inputs()
    if change == "aggregator":
        job["source"] = "freehire"
    if change == "stale":
        job["observed_at"] = (now - timedelta(days=2)).isoformat()
    if change == "mismatch":
        job["description"] = "Python. Apply at careers@elsewhere.com."
    if change == "not_invited":
        job["description"] = "Python. Privacy requests legal@example.com."
    if change == "conflict":
        job["matching"][0]["categories"]["explicit_hard_failures"] = ["graduation"]
    if change == "unverified_skills":
        cfg["profile"]["candidate"]["skills"]["status"] = "unconfirmed"
    assert candidates([job], cfg, now=now) == []
