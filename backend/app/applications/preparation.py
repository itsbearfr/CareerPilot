import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field

from app.applications.domain import ApplicationError, digest
from app.matching.engine import match
from app.matching.inputs import PrivateBundle, validate_sources
from app.matching.schemas import Evidence, JobRequirements, MatchRequest, StrictModel


class Resume(StrictModel):
    family: Literal["ai", "sde"]
    version: str = Field(min_length=1)
    asset_ref: str = Field(pattern=r"^sandbox://resumes/[a-z0-9._/-]+$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved: bool = False
    approval_ref: str = Field(min_length=1)


class Question(StrictModel):
    key: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=1000)
    candidate_field: (
        Literal["full_name", "contact_email", "degree", "graduation_year", "skills"] | None
    ) = None
    requires_confirmation: bool = False


class PreparedAnswer(StrictModel):
    key: str
    text: str | None
    evidence: list[Evidence] = Field(default_factory=list)
    blocker: str | None = None


class Package(StrictModel):
    mode: Literal["sandbox"] = "sandbox"
    candidate_ref: str
    campaign_ref: str
    job_ref: str
    eligibility: Literal["eligible", "ineligible", "uncertain"]
    score: int | None
    resume: Resume | None
    answers: list[PreparedAnswer]
    blockers: list[str]
    input_hash: str
    source_hashes: dict[str, str]
    created_at: datetime
    expires_at: datetime
    package_hash: str = ""

    def content_hash(self):
        return digest(self.model_dump(mode="json", exclude={"package_hash"}))


class SandboxDocumentImporter:
    """Imports approved, structured fixtures; no Google client or credential access."""

    def load(self, bundle: dict, snapshots: dict, now: datetime):
        parsed = PrivateBundle.model_validate(bundle)
        required = {"campaign_configuration", "candidate_profile", "application_answers"}
        if set(snapshots) != required:
            raise ApplicationError("three_sandbox_documents_required")
        ids = {s["document_id"] for s in snapshots.values()}
        if len(ids) != 3 or any(not i.startswith("sandbox-") for i in ids):
            raise ApplicationError("synthetic_document_ids_required")
        validate_sources(parsed, snapshots, ids, now, access_kind="sandbox_fixture")
        if not parsed.candidate.candidate_ref.startswith("sandbox-"):
            raise ApplicationError("synthetic_candidate_required")
        return parsed


def prepare(
    bundle: PrivateBundle,
    snapshots: dict,
    job: JobRequirements,
    family: str,
    resumes: list[Resume],
    questions: list[Question],
    now: datetime,
    duplicate_checked: bool = False,
) -> Package:
    # Revalidate provenance at the boundary, even for a previously imported bundle.
    SandboxDocumentImporter().load(bundle.model_dump(mode="json"), snapshots, now)
    if len({q.key for q in questions}) != len(questions):
        raise ApplicationError("duplicate_question_keys")
    decision = match(
        MatchRequest(
            candidate=bundle.candidate,
            campaign=bundle.campaign,
            job=job,
            as_of=now.astimezone(ZoneInfo(bundle.campaign.timezone)).date(),
            duplicate_known=False if duplicate_checked else None,
        )
    )
    blockers = [] if decision.eligibility == "eligible" else ["eligibility_" + decision.eligibility]
    approved = [r for r in resumes if r.family == family and r.approved]
    resume = approved[0] if len(approved) == 1 else None
    if resume is None:
        blockers.append("approved_resume_missing_or_ambiguous")
    answers = []
    bank = {a.question: a for a in bundle.answers}
    for q in questions:
        answer = PreparedAnswer(key=q.key, text=None, blocker="unverified_answer")
        saved = bank.get(q.text)
        personal = re.search(
            r"\b(attest|certify|consent|sponsor|sponsorship|authorized|relocate|disability|gender|race|nationality)\b",
            q.text,
            re.I,
        )
        if (
            q.requires_confirmation
            or personal
            or (saved and saved.category == "personal_confirmation")
        ):
            answer.blocker = "personal_confirmation_required"
        elif q.candidate_field:
            fact = getattr(bundle.candidate, q.candidate_field)
            if fact.known() is not None:
                value = fact.known()
                answer.text = ", ".join(value) if isinstance(value, list) else str(value)
                answer.evidence = fact.evidence
                answer.blocker = None
        elif saved and saved.answer.known() is not None:
            # Deterministic reuse of approved facts. Templates remain drafts for human tailoring.
            if saved.category == "fact" and not re.search(r"\[.+?\]|\{.+?\}", saved.answer.value):
                answer.text, answer.evidence, answer.blocker = (
                    saved.answer.value,
                    saved.answer.evidence,
                    None,
                )
            else:
                answer.blocker = "template_requires_review"
        if answer.blocker:
            blockers.append(q.key + ":" + answer.blocker)
        answers.append(answer)
    expiry = min(
        datetime.fromisoformat(s["retrieved_at"]) + timedelta(hours=24) for s in snapshots.values()
    )
    package = Package(
        candidate_ref=bundle.candidate.candidate_ref,
        campaign_ref=bundle.campaign.campaign_id,
        job_ref=job.job_ref,
        eligibility=decision.eligibility,
        score=decision.score,
        resume=resume,
        answers=answers,
        blockers=blockers,
        input_hash=digest(
            {"bundle": bundle.model_dump(mode="json"), "job": job.model_dump(mode="json")}
        ),
        source_hashes={k: v["sha256"] for k, v in snapshots.items()},
        created_at=now.astimezone(UTC),
        expires_at=expiry,
    )
    package.package_hash = package.content_hash()
    return package
