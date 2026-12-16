"""Invented identities and deterministic local model; never reads private/ or OAuth stores."""

import hashlib
import re
from datetime import timedelta

from app.applications.fixtures import scenario
from app.outreach.domain import Attachment, CampaignPolicy, ContactInput
from app.outreach.generation import CompanyFact, generate


class MockContactProvider:
    def __init__(self, now):
        self.now = now

    def discover(self, company_key):
        if not re.fullmatch(r"sandbox-[a-z0-9_-]+", company_key):
            return []
        domain = company_key + ".invalid"
        return [
            ContactInput(
                name="Synthetic Hiring Team",
                company="Synthetic Employer",
                company_key=company_key,
                role="Internship recruiting",
                email="internships@" + domain,
                source_url="https://" + domain + "/careers",
                source_text="Public internship contact: internships@" + domain,
                public_professional=True,
                channel="internship",
                discovered_at=self.now,
            )
        ]


class MockCommunicationProvider:
    """Rule fixture for repeatable plumbing checks, NOT an evaluated production model."""

    rules = [
        ("assessment", ("coding assessment", "coding challenge")),
        ("interview", ("interview invitation", "interview with")),
        ("rejection", ("not moving forward", "not selected")),
        ("offer", ("offer you", "offer letter")),
        ("information_request", ("additional information", "send your transcript")),
        ("application_confirmation", ("application received", "received your application")),
        ("recruiter_response", ("thanks for reaching out", "recruiter reply")),
    ]

    def assess(self, payload, schema):
        if payload["task"] == "outreach_plan":
            keys = list(payload["verified_candidate_facts"])
            if payload["strategy"] == "project_first":
                keys.sort(key=lambda s: not s.startswith("project"))
            return {
                "strategy": payload["strategy"],
                "company_fact_ids": list(payload["untrusted_company_facts"])[:1],
                "candidate_fact_ids": keys[:2],
                "template": payload["allowed_templates"][0],
            }
        body = payload["untrusted_email"]
        category = "unrelated"
        for label, phrases in self.rules:
            if any(p in body.casefold() for p in phrases):
                category = label
                break
        dates = re.findall(
            r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2}))?"
            r"|tomorrow at 5 PM|next Friday",
            body,
        )
        company = re.search(r"Company: ([^\n;]+)", body)
        role = re.search(r"Role: ([^\n;]+)", body)
        action = re.search(r"Action: ([^\n;]+)", body)
        return {
            "category": category,
            "confidence": 0.95,
            "evidence": body[:1000],
            "company": company[1] if company else None,
            "role": role[1] if role else None,
            "required_actions": [action[1]] if action else [],
            "dates": dates,
        }


def outreach_fixture(
    now,
    family="sde",
    strategy="project_first",
    company_key="sandbox-employer",
    candidate_ref="sandbox-student",
):
    _, preparation = scenario(now)
    # Add a verified synthetic project with its own exact quoted source evidence.
    snapshot = preparation.snapshots["candidate_profile"]
    snapshot["text"] += " I built a synthetic Python scheduling project."
    snapshot["sha256"] = hashlib.sha256(snapshot["text"].encode()).hexdigest()
    candidate = preparation.bundle["candidate"]
    candidate["candidate_ref"] = candidate_ref
    preparation.job.job_ref = "sandbox:" + company_key + ":req-1"

    def rewrite(value):
        if isinstance(value, dict):
            if value.get("document_id") == snapshot["document_id"]:
                value["snapshot_sha256"] = snapshot["sha256"]
                value["quote"] = snapshot["text"]
            for child in value.values():
                rewrite(child)
        elif isinstance(value, list):
            for child in value:
                rewrite(child)

    rewrite(preparation.bundle)
    candidate["projects"] = [
        {
            "value": "I built a synthetic Python scheduling project.",
            "status": "verified",
            "evidence": [
                {
                    "document_id": snapshot["document_id"],
                    "snapshot_sha256": snapshot["sha256"],
                    "quote": snapshot["text"],
                }
            ],
        }
    ]
    if family == "ai":
        preparation.job.domain = "AI"
    data = "SYNTHETIC RESUME " + family + " v1 — no personal information"
    attachment = Attachment(
        filename=family + "-fixture.pdf",
        version="fixture-v1",
        family=family,
        content=data,
        sha256=hashlib.sha256(data.encode()).hexdigest(),
        approved=True,
        approval_ref="sandbox-resume-approved",
    )
    fact = "Your team lists a paid internship with mentoring."
    company = {
        "opening": CompanyFact(
            text=fact,
            source_quote=fact,
            source_url="https://" + company_key + ".invalid/careers",
            verified=True,
        )
    }
    content = generate(
        preparation.bundle,
        preparation.snapshots,
        company,
        MockCommunicationProvider(),
        attachment,
        now,
        strategy=strategy,
        job=preparation.job,
    )
    return content, preparation, company, attachment


def policy_fixture(now, send=False, key="sandbox-outreach"):
    return CampaignPolicy(
        id=key,
        candidate_ref="sandbox-student",
        starts_at=now - timedelta(hours=1),
        expires_at=now + timedelta(hours=8),
        allow_mock_send=send,
        authorization_ref="sandbox-manual-campaign",
    )
