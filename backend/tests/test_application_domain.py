import socket
from datetime import UTC, datetime, timedelta

import pytest
from app.applications.domain import (
    ApplicationError,
    NewApplication,
    Status,
    canonical_url,
    require_sandbox,
    require_transition,
)
from app.applications.fixtures import scenario
from app.applications.preparation import Question, SandboxDocumentImporter, prepare
from app.integrations.sheets_sandbox import MockSheetsTransport, SheetsQueueAdapter
from pydantic import ValidationError

# Acceptance contract independent of implementation routing. Includes every allowed edge.
EDGES = """
discovered:evaluating,closed
evaluating:eligible,ineligible,needs_information,blocked
eligible:prepared,needs_information,closed
ineligible:evaluating,closed
needs_information:evaluating,closed
prepared:approved,evaluating,closed
approved:processing,evaluating,closed
processing:submitted,failed,blocked,needs_verification
failed:evaluating,closed
blocked:evaluating,closed
needs_verification:submitted,failed
submitted:assessment,interview,rejected,offer,closed
assessment:interview,rejected,offer,closed
interview:rejected,offer,closed
rejected:closed
offer:closed
closed:
"""
EXPECTED = {
    (line.split(":")[0], target)
    for line in EDGES.strip().splitlines()
    for target in line.split(":")[1].split(",")
    if target
}


@pytest.mark.parametrize("source", list(Status))
@pytest.mark.parametrize("target", list(Status))
def test_complete_transition_matrix(source, target):
    if (source, target) in EXPECTED:
        require_transition(source, target)
    else:
        with pytest.raises(ApplicationError, match="invalid_transition"):
            require_transition(source, target)


def test_conservative_canonicalization():
    assert canonical_url(" https://Careers.Example.invalid/Job/1/?cycle=2027#apply ") == (
        "https://careers.example.invalid/Job/1?cycle=2027"
    )
    assert canonical_url("https://example.invalid/job?id=1") != canonical_url(
        "https://example.invalid/job?id=2"
    )
    with pytest.raises(ValueError):
        canonical_url("https://real-employer.com/job/1")


@pytest.mark.parametrize("family", ["sde", "ai"])
def test_approved_resume_and_source_grounded_answers(family):
    now = datetime(2026, 11, 30, tzinfo=UTC)
    _, p = scenario(now)
    bundle = SandboxDocumentImporter().load(p.bundle, p.snapshots, now)
    package = prepare(bundle, p.snapshots, p.job, family, p.resumes, p.questions, now, True)
    assert package.blockers == []
    assert package.resume.family == family
    assert package.answers[0].text == "Sandbox Student"
    assert all(a.evidence for a in package.answers)
    assert package.package_hash == package.content_hash()


@pytest.mark.parametrize(
    "case", ["resume", "eligibility", "unknown", "template", "personal", "duplicate"]
)
def test_missing_and_uncertain_inputs_block_preparation(case):
    now = datetime(2026, 11, 30, tzinfo=UTC)
    _, p = scenario(now)
    if case == "resume":
        p.resumes[0].approved = False
    if case == "eligibility":
        p.job.paid = None
    if case == "unknown":
        p.questions = [Question(key="email", text="Email?", candidate_field="contact_email")]
    if case == "template":
        p.questions = [Question(key="why", text="Why this company?")]
    if case == "personal":
        p.questions = [
            Question(key="certify", text="Can you certify this?", candidate_field="full_name")
        ]
    bundle = SandboxDocumentImporter().load(p.bundle, p.snapshots, now)
    package = prepare(
        bundle, p.snapshots, p.job, p.family, p.resumes, p.questions, now, case != "duplicate"
    )
    assert package.blockers
    if case in {"unknown", "template", "personal"}:
        assert package.answers[0].text is None


@pytest.mark.parametrize("case", ["stale", "changed", "live", "missing"])
def test_document_import_preserves_provenance_and_scope(case):
    now = datetime(2026, 11, 30, tzinfo=UTC)
    _, p = scenario(now)
    doc = p.snapshots["candidate_profile"]
    if case == "stale":
        doc["retrieved_at"] = (now - timedelta(hours=25)).isoformat()
    elif case == "changed":
        doc["text"] = "altered"
    elif case == "live":
        doc["access"] = "careerpilot_independent_oauth"
    else:
        del p.snapshots["candidate_profile"]
    with pytest.raises((ValueError, ApplicationError)):
        SandboxDocumentImporter().load(p.bundle, p.snapshots, now)


def test_sandbox_has_no_network_or_google_credential_dependency(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("external operation attempted")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    import keyring

    monkeypatch.setattr(keyring, "get_keyring", forbidden)
    now = datetime(2026, 11, 30, tzinfo=UTC)
    data, p = scenario(now)
    bundle = SandboxDocumentImporter().load(p.bundle, p.snapshots, now)
    prepare(bundle, p.snapshots, p.job, p.family, p.resumes, p.questions, now, True)
    adapter = SheetsQueueAdapter(MockSheetsTransport())
    assert adapter.read("Queue")
    adapter.close()
    with pytest.raises(ApplicationError):
        SheetsQueueAdapter(MockSheetsTransport(), spreadsheet_id="real-sheet-id")
    with pytest.raises(ApplicationError):
        SheetsQueueAdapter(None)
    with pytest.raises(ApplicationError):
        require_sandbox("live")
    with pytest.raises(ApplicationError):
        require_sandbox(real_submission_owner="careerpilot")
    with pytest.raises(ValidationError):
        NewApplication.model_validate({**data.model_dump(), "mode": "live"})
