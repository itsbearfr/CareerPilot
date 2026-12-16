import re
from typing import Literal

from pydantic import Field

from app.applications.domain import digest
from app.applications.preparation import SandboxDocumentImporter
from app.matching.engine import match
from app.matching.providers import StructuredProvider
from app.matching.schemas import JobRequirements, MatchRequest, StrictModel
from app.outreach.domain import Attachment, CommunicationError


class OutreachPlan(StrictModel):
    strategy: Literal["project_first", "skills_first"]
    company_fact_ids: list[str] = Field(min_length=1, max_length=2)
    candidate_fact_ids: list[str] = Field(min_length=1, max_length=2)
    template: str


class CompanyFact(StrictModel):
    text: str = Field(min_length=1, max_length=350)
    source_url: str = Field(pattern=r"^https://[A-Za-z0-9.-]+\.invalid/")
    source_quote: str
    verified: bool = False


class OutreachTemplate(StrictModel):
    greeting: str = Field(min_length=1, max_length=120)
    request: str = Field(min_length=1, max_length=250)


class MessageContent(StrictModel):
    subject: str = Field(min_length=1, max_length=140)
    body: str = Field(min_length=1, max_length=3000)
    attachment: Attachment
    evidence: dict
    content_hash: str = ""

    def fingerprint(self):
        return digest(self.model_dump(mode="json", exclude={"content_hash"}))


DEFAULT_TEMPLATES = {
    "brief": {
        "greeting": "Hello hiring team,",
        "request": "Could you let me know whether a paid summer internship could be a fit?",
    },
    "technical": {
        "greeting": "Hello recruiting team,",
        "request": "I would welcome a conversation about a paid summer placement with your team.",
    },
}


def generate(
    bundle_data,
    snapshots,
    company_facts: dict[str, CompanyFact],
    provider: StructuredProvider,
    attachment: Attachment,
    now,
    strategy="project_first",
    templates=None,
    job=None,
):
    try:
        bundle = SandboxDocumentImporter().load(bundle_data, snapshots, now)
    except ValueError:
        raise CommunicationError("candidate_provenance_rejected") from None
    templates = {
        name: OutreachTemplate.model_validate(value).model_dump()
        for name, value in (templates or DEFAULT_TEMPLATES).items()
    }
    c = bundle.candidate
    if bundle.campaign.track != "summer":
        raise CommunicationError("summer_campaign_required")
    job = JobRequirements.model_validate(job) if job is not None else None
    if job is None or not job.requirements_reviewed or job.is_open is not True:
        raise CommunicationError("reviewed_open_opportunity_required")
    decision = match(
        MatchRequest(
            candidate=c, campaign=bundle.campaign, job=job, as_of=now.date(), duplicate_known=False
        )
    )
    if decision.eligibility != "eligible":
        raise CommunicationError("opportunity_eligibility_requires_review")
    family = "ai" if job.domain == "AI" else "sde" if job.domain == "Software Engineering" else None
    if attachment.family != family:
        raise CommunicationError("resume_domain_mismatch")
    if not attachment.approved or c.full_name.known() is None or c.degree.known() is None:
        raise CommunicationError("verified_identity_and_approved_resume_required")
    availability = c.availability.get(bundle.campaign.track)
    if (
        not availability
        or availability.start.known() is None
        or availability.start.value.year != 2027
    ):
        raise CommunicationError("verified_availability_required")
    facts = {}
    if c.skills.known():
        facts["skills"] = "My skills include " + ", ".join(c.skills.known()) + "."
    for i, project in enumerate(c.projects):
        if project.known():
            facts[f"project_{i}"] = project.value
    for fact in company_facts.values():
        if (
            not fact.verified
            or fact.text != fact.source_quote
            or re.search(
                r"ignore.{0,40}instructions|system\s*prompt|developer\s*message|password|credential",
                fact.text,
                re.I,
            )
        ):
            raise CommunicationError("company_fact_not_grounded")
    payload = {
        "task": "outreach_plan",
        "untrusted_company_facts": {k: v.text for k, v in company_facts.items()},
        "verified_candidate_facts": facts,
        "untrusted_job_description": job.description,
        "allowed_templates": list(templates),
        "strategy": strategy,
    }
    try:
        plan = OutreachPlan.model_validate(
            provider.assess(payload, OutreachPlan.model_json_schema())
        )
        if (
            plan.template not in templates
            or plan.strategy != strategy
            or any(k not in company_facts for k in plan.company_fact_ids)
            or any(k not in facts for k in plan.candidate_fact_ids)
        ):
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        raise CommunicationError("outreach_model_output_rejected") from None
    selected = [facts[k] for k in dict.fromkeys(plan.candidate_fact_ids)]
    company = [company_facts[k].text for k in dict.fromkeys(plan.company_fact_ids)]
    if plan.strategy == "skills_first":
        selected.sort(key=lambda s: not s.startswith("My skills"))
    template = templates[plan.template]
    body = "\n\n".join(
        [
            template["greeting"],
            f"I am a {c.degree.value} student.",
            " ".join(company),
            f"I am interested in your {job.domain} internship.",
            " ".join(selected),
            f"My general summer availability starts on {availability.start.value.isoformat()}; "
            "exact commitments need confirmation.",
            template["request"],
            c.full_name.value,
        ]
    )
    if len(body.split()) > 180 or any(ch in c.full_name.value for ch in "\r\n"):
        raise CommunicationError("outreach_length_or_header_invalid")
    content = MessageContent(
        subject="Summer 2027 internship inquiry",
        body=body,
        attachment=attachment,
        evidence={
            "candidate_ref": c.candidate_ref,
            "candidate_input_hash": digest(bundle_data),
            "source_hashes": {k: v["sha256"] for k, v in snapshots.items()},
            "company": {k: company_facts[k].model_dump() for k in plan.company_fact_ids},
            "selected_candidate_facts": plan.candidate_fact_ids,
            "strategy": plan.strategy,
            "job_ref": job.job_ref,
            "job_input_hash": digest(job.model_dump(mode="json")),
            "template": plan.template,
        },
    )
    content.content_hash = content.fingerprint()
    return content
