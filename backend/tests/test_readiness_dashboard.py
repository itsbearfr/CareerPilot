"""Offline readiness presentation: never an approval engine or network client."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "backend/app/dashboard/static/readiness.js"


def assess(job, reviews=None, track="summer_2027"):
    node = shutil.which("node")
    assert node, "Installed Node is required for this local JavaScript check"
    program = SCRIPT.read_text(encoding="utf-8") + (
        "\nprocess.stdout.write(JSON.stringify(CPReadiness.assess("
        + json.dumps(job)
        + ","
        + json.dumps(reviews or [])
        + ","
        + json.dumps(track)
        + ")));"
    )
    result = subprocess.run(
        [node, "-"],
        input=program,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=10,
        check=True,
    )
    return json.loads(result.stdout)


def job(categories=None):
    return {
        "company": "Synthetic Employer",
        "title": "AI Intern",
        "application_url": "https://employer.invalid/job",
        "resume_family": "ai",
        "score": 100,
        "eligibility": "eligible",
        "matching": [
            {"track": "summer_2027", "alignment_score": 100, "categories": categories or {}}
        ],
    }


def test_high_score_and_empty_blocker_lists_never_create_permission():
    r = assess(job())
    assert r["ready"] is False and r["liveLimit"] == 0 and r["owner"] == "Bear"
    assert r["eligibility"].startswith("Uncertain")
    assert r["gates"][-1]["state"] == "Not issued"
    assert r["gates"][2]["state"] == "Unknown"


def test_missing_campaign_is_unknown_not_ineligible():
    r = assess(job(), track="six_month_remote")
    assert r["eligibility"] == "Not evaluated" and r["score"] is None
    assert not r["hard"] and not r["availability"]


@pytest.mark.parametrize(
    "category", ["explicit_hard_failures", "temporary_availability_mismatches"]
)
def test_explicit_conflicts_distinct_from_missing_information(category):
    r = assess(job({category: ["hours_per_week_exceeds_availability"]}))
    assert r["eligibility"] == "Ineligible under current terms"
    assert "explicit conflict" in r["next"]


def test_candidate_and_employer_confirmations_are_separate():
    r = assess(
        job(
            {
                "missing_employer_information": ["employer_hours"],
                "unconfirmed_candidate_information": ["candidate_weekly_hours"],
            }
        )
    )
    assert "examination" in r["employer"][0]
    assert "separately approved college availability" in r["candidate"][0]


@pytest.mark.parametrize(
    "family,status,sha",
    [("sde", "verified", "a" * 64), ("ai", "pending", "a" * 64), ("ai", "verified", "bad")],
)
def test_unverified_or_wrong_asset_cannot_be_cleared(family, status, sha):
    reviews = [
        {
            "url": "https://employer.invalid/job",
            "package": {"resume": {"family": family, "status": status, "sha256": sha}},
        }
    ]
    assert "not verified" in assess(job(), reviews)["asset"]


def test_review_hash_is_information_not_submission_approval():
    reviews = [
        {
            "url": "https://employer.invalid/job",
            "package": {
                "campaign_ref": "old-campaign",
                "version": 2,
                "package_hash": "a" * 64,
                "submission_authorized": True,
                "resume": {"family": "ai", "status": "verified", "sha256": "b" * 64},
            },
        }
    ]
    r = assess(job(), reviews)
    assert r["packageHash"] == "a" * 64 and r["packageCampaign"] == "old-campaign"
    assert r["ready"] is False and r["gates"][-2]["state"] == "Not granted"


def test_proposal_is_exact_inert_and_bounded():
    p = json.loads((ROOT / "config/milestone2_verification_proposal.json").read_text())
    assert p["enabled"] is False and p["live_execution_limit"] == 0
    assert len(p["requests"]) == p["maximum_gets"] == 17
    urls = [r["url"] for r in p["requests"]]
    assert len(set(urls)) == 17 and all("*" not in u for u in urls)
    assert all(r["method"] == "GET" and r["maximum_attempts"] == 1 for r in p["requests"])
    assert p["browser_sessions"] == 0 and p["redirects"] is False
    for row in p["requests"]:
        if "questions=true" in row["url"]:
            assert row["depends_on"] == ["G1", "G2"]


def test_readiness_does_not_expose_execution_or_html_injection():
    static = ROOT / "backend/app/dashboard/static"
    js = (static / "readiness.js").read_text() + (static / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js
    assert "textContent" in js
    assert "fetch(" not in SCRIPT.read_text()
    html = (static / "index.html").read_text(encoding="utf-8")
    assert 'id="ready-gates"' in html and 'data-page="readiness"' in html
