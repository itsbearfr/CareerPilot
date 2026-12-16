"""Synthetic fixtures shared by the reproducible demo and tests; no private file reads."""

import hashlib
from datetime import datetime

from app.applications.domain import NewApplication
from app.applications.service import PreparationInput


def scenario(now: datetime):
    texts = {
        "candidate_profile": "Sandbox Student; BTech; graduating 2028; "
        "lives and authorized in India. "
        "Skills: Python, SQL. Available 2027-05-20 through 2027-08-31, maximum 20 hours/week.",
        "campaign_configuration": "Synthetic summer Software Engineering and AI internships. "
        "Paid only. "
        "Read-only matching and sandbox preparation. Bear remains real submission owner.",
        "application_answers": "I use Python and SQL. Personal declarations require confirmation. "
        "I want to work at [company].",
    }
    snapshots = {
        role: {
            "document_id": "sandbox-" + role,
            "revision_id": "fixture-v1",
            "text": content,
            "sha256": hashlib.sha256(content.encode()).hexdigest(),
            "retrieved_at": now.isoformat(),
            "access": "sandbox_fixture",
        }
        for role, content in texts.items()
    }

    def evidence(role):
        return {
            "document_id": snapshots[role]["document_id"],
            "snapshot_sha256": snapshots[role]["sha256"],
            "quote": texts[role],
        }

    def fact(value, role="candidate_profile"):
        return {"value": value, "status": "verified", "evidence": [evidence(role)]}

    candidate = {
        "candidate_ref": "sandbox-student",
        "full_name": fact("Sandbox Student"),
        "degree": fact("BTech"),
        "graduation_year": fact(2028),
        "residence_country": fact("India"),
        "authorized_countries": fact(["India"]),
        "skills": fact(["Python", "SQL"]),
        "availability": {
            "summer": {
                "start": fact("2027-05-20"),
                "end": fact("2027-08-31"),
                "max_hours_per_week": fact(20),
            }
        },
    }
    bundle = {
        "candidate": candidate,
        "campaign": {
            "campaign_id": "sandbox-summer",
            "track": "summer",
            "domains": ["Software Engineering", "AI"],
        },
        "campaign_evidence": [evidence("campaign_configuration")],
        "answers": [
            {
                "question": "What tools do you use?",
                "category": "fact",
                "answer": fact("I use Python and SQL.", "application_answers"),
            },
            {
                "question": "Why this company?",
                "category": "adaptable",
                "answer": fact("I want to work at [company].", "application_answers"),
            },
            {"question": "Can you certify this?", "category": "personal_confirmation"},
        ],
    }
    description = (
        "Synthetic paid Software Engineering internship, accepting applications. "
        "Remote in India; no existing work authorization required. BTech, graduates of 2028. "
        "June 1 through August 1, 2027, 15 hours/week. Python required, SQL preferred. Mentoring."
    )
    job = {
        "job_ref": "sandbox:employer:req-1",
        "description": description,
        "requirements_reviewed": True,
        "is_internship": True,
        "is_open": True,
        "paid": True,
        "domain": "Software Engineering",
        "work_mode": "remote",
        "remote_countries": ["India"],
        "requires_existing_work_authorization": False,
        "degrees": ["BTech"],
        "graduation_years": [2028],
        "start": "2027-06-01",
        "end": "2027-08-01",
        "hours_per_week": 15,
        "mandatory_skills": ["Python"],
        "preferred_skills": ["SQL"],
        "growth_evidence": "Mentoring.",
    }
    job["evidence"] = {
        key: description
        for key in job
        if key not in {"job_ref", "description", "requirements_reviewed"}
    }
    resumes = [
        {
            "family": family,
            "version": family + "-fixture-v1",
            "asset_ref": "sandbox://resumes/" + family + ".pdf",
            "sha256": hashlib.sha256((family + " synthetic resume").encode()).hexdigest(),
            "approved": True,
            "approval_ref": "sandbox-manual-approval-v1",
        }
        for family in ("sde", "ai")
    ]
    data = NewApplication(
        candidate_ref="sandbox-student",
        campaign_ref="sandbox-summer",
        job_key=job["job_ref"],
        company="Synthetic Employer",
        title="Synthetic Software Intern",
        application_url="https://careers.example.invalid/jobs/1",
        owner="bear",
    )
    preparation = PreparationInput(
        bundle=bundle,
        snapshots=snapshots,
        job=job,
        family="sde",
        resumes=resumes,
        questions=[
            {"key": "name", "text": "What is your full name?", "candidate_field": "full_name"},
            {"key": "tools", "text": "What tools do you use?"},
        ],
        duplicate_checked=True,
    )
    return data, preparation
