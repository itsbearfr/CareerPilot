"""Synthetic onboarding, bounded uploads and real local browser layouts."""
# ruff: noqa: F401,F811

import io
import socket
import threading
import time
from contextlib import contextmanager

import pytest
import uvicorn
from app.dashboard.api import create_dashboard
from app.profiles.database import ready
from docx import Document
from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas
from test_application_postgres import db
from test_browser_worker import browser_db
from test_candidate_profiles import (
    GRANT,
    JOB,
    KEY,
    LEGACY,
    TOKEN,
    client,
    legacy,
    profiles,
    seed_legacy,
)

pytestmark = pytest.mark.integration

LINES = [
    "Alex Example",
    "Education",
    "Example College, BSc expected 2028",
    "Skills",
    "NLP, Pythn",
    "Projects",
    "Language lab - NLP analysis",
    "Service lab - Backend APIs",
    "Experience",
    "Example lab assistant",
    "Certifications",
    "Example course",
    "Achievements",
    "Built a fictional prototype",
    "https://github.com/example/synthetic",
    "https://portfolio.invalid/",
]


def resume(suffix="docx", lines=LINES):
    stream = io.BytesIO()
    if suffix == "docx":
        doc = Document()
        for line in lines:
            doc.add_paragraph(line)
        doc.save(stream)
    else:
        doc = Canvas(stream)
        for i, line in enumerate(lines):
            doc.drawString(40, 800 - 20 * i, line)
        doc.save()
    return stream.getvalue()


def send(http, raw, version, suffix="docx"):
    return http.post(
        f"/api/v2/resumes?expected_version={version}",
        content=raw,
        headers={"X-Document-Name": "fictional." + suffix},
    )


@pytest.mark.parametrize("suffix", ["docx", "pdf"])
def test_extract_correct_confirm_restart_and_replace(profiles, tmp_path, suffix):
    original = seed_legacy(profiles)
    with client(profiles, assistant_config={"storage_root": tmp_path}) as http:
        assert http.post("/api/v2/profile", json={"mode": "resume"}).status_code == 200
        raw = resume(suffix)
        result = send(http, raw, 1, suffix)
        assert result.status_code == 200, result.text
        view = result.json()
        assert {f["kind"] for f in view["facts"]} == {
            "full_name",
            "education",
            "graduation_year",
            "project",
            "skill",
            "experience",
            "achievement",
            "certification",
            "github",
            "portfolio",
        }
        assert all(
            f["status"] == "proposed"
            and f["quote"]
            and view["resumes"][0]["sha256"] in f["reference"]
            for f in view["facts"]
        )
        assert sum(f["kind"] == "project" for f in view["facts"]) == 2
        assert send(http, raw, 2, suffix).json() == view
        decisions = [
            {
                "id": f["id"],
                "action": "confirm",
                **(
                    {"correction": {"kind": "skill", "value": "Python"}}
                    if f["value"] == "Pythn"
                    else {}
                ),
            }
            for f in view["facts"]
        ]
        v = http.post(
            "/api/v2/profile/review", json={"expected_version": 2, "decisions": decisions}
        ).json()
        assert {
            f["value"] for f in v["facts"] if f["status"] == "confirmed" and f["kind"] == "skill"
        } == {"Python", "NLP"}
        assert http.get("/api/v2/profile/evidence").json() == []
        assert (
            http.post(
                "/api/v2/onboarding",
                json={"expected_version": 3, "step": "complete", "confirm": True},
            ).json()["completeness"]["pending"]
            == 0
        )
        new = resume(
            "docx",
            [
                "Name: Alex Example",
                "Skills",
                "Python, Rust",
                "Projects",
                "Revised synthetic project",
            ],
        )
        assert send(http, new, 1).status_code == 409
        assert len(list(tmp_path.iterdir())) == 1
        changed = send(http, new, 4).json()
        assert len(changed["resumes"]) == 2 and len(list(tmp_path.iterdir())) == 2
        assert changed["resumes"][0] == view["resumes"][0]
        after = legacy(profiles)
        assert after["packages"] == original["packages"] == [GRANT]
        assert after["assistant"]["base_id"] == KEY
        assert after["assistant"]["documents"][KEY] == original["assistant"]["documents"][KEY]
        assert all(
            after["assistant"]["documents"][r["sha256"]]["status"] == "uploaded_unapproved"
            for r in changed["resumes"]
        )
    with client(profiles, assistant_config={"storage_root": tmp_path}) as again:
        assert again.get("/api/v2/profile").json() == changed
        search = again.post("/api/v2/search", json={}).json()
        assert search["items"][0]["skills"] == ["Python"]


def test_invalid_uploads_never_register_and_errors_redacted(profiles, tmp_path):
    with client(
        profiles, assistant_config={"storage_root": tmp_path, "upload_limit_bytes": 4096}
    ) as http:
        http.post("/api/v2/profile", json={})
        for raw, suffix, code in [
            (b"FICTIONAL_PRIVATE", "pdf", 409),
            (b"bad", "docx", 409),
            (b"bad", "html", 409),
            (b"x" * 5000, "pdf", 413),
        ]:
            r = send(http, raw, 1, suffix)
            assert r.status_code == code and "FICTIONAL_PRIVATE" not in r.text
        assert http.get("/api/v2/profile").json()["resumes"] == []
        assert not list(tmp_path.iterdir())


def test_preparation_is_advisory_and_does_not_mutate_campaign_projection(profiles, tmp_path):
    original = seed_legacy(profiles)
    with client(profiles, profile=LEGACY, assistant_config={"storage_root": tmp_path}) as http:
        dry = http.post("/api/v2/migration", json={}).json()
        assert http.post(
            "/api/v2/migration", json={"apply": True, "source_sha256": dry["source_sha256"]}
        ).json()["integrity"]
        app = http.app
        app.state.catalog = [
            {
                **JOB,
                "mandatory_skills": ["Python", "Go"],
                "matching": [{"track": "summer_2027", "alignment_score": 70, "categories": {}}],
            }
        ]
        key = http.post("/api/v2/search", json={}).json()["items"][0]["key"]
        result = http.post("/api/v2/preview", json={"key": key, "expected_version": 1})
        assert result.status_code == 200, result.text
        advice = result.json()
        assert advice["missing_evidence"] == ["Go"] and advice["verified_skills"] == [
            "NLP",
            "Python",
        ]
        assert not advice["submission_authorized"] and advice["campaign_projection_hash"]
        assert "exact_package_submission_approval" in advice["blockers"]
        assert (
            http.post(
                "/api/v2/preview", json={"key": key, "expected_version": 1, "track": "winter"}
            ).status_code
            == 422
        )
        assert legacy(profiles) == original


@contextmanager
def browser(profiles, root, width, workspace):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    app = create_dashboard(
        profiles.sessions.kw["bind"],
        TOKEN,
        port=port,
        catalog=[JOB],
        assistant_config={"storage_root": root} if workspace else None,
        profiles_enabled=True,
    )
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    thread.start()
    errors = []
    try:
        deadline = time.monotonic() + 15
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started
        with sync_playwright() as pw:
            chromium = pw.chromium.launch(headless=True)
            context = chromium.new_context(
                viewport={"width": width, "height": 844}, service_workers="block"
            )

            def boundary(route):
                if route.request.url.startswith(origin + "/"):
                    route.continue_()
                else:
                    errors.append("external")
                    route.abort()

            context.route("**/*", boundary)
            p = context.new_page()
            p.set_default_timeout(12000)
            p.on("pageerror", lambda error: errors.append(type(error).__name__))
            p.goto(origin + "/#" + TOKEN)
            p.locator("#workspace").wait_for(state="visible")
            p.get_by_role("link", name="My profile", exact=True).click()
            p.locator("#content h1").wait_for()
            yield p
            assert not errors
            chromium.close()
    finally:
        server.should_exit = True
        thread.join(15)
        listener.close()
        assert not thread.is_alive()


def click(p, name):
    picker = p.get_by_role("combobox", name="Jump to a profile step")
    if picker.is_visible() and name in picker.locator("option").all_text_contents():
        picker.select_option(label=name)
    else:
        p.get_by_role("button", name=name, exact=True).click()
    p.locator("#content:not([aria-busy])").wait_for()
    expect(p.locator("#status")).to_be_hidden()
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.browser
@pytest.mark.parametrize("width,workspace", [(1440, False), (390, True)])
def test_blank_student_full_journey_and_restart(profiles, tmp_path, width, workspace):
    with browser(profiles, tmp_path, width, workspace) as p:
        click(p, "Start blank")
        p.locator('[name="full_name"]').fill("Alex Example")
        click(p, "Save and continue")
        p.locator('[name="education"]').fill("Fictional College")
        p.locator('[name="graduation_year"]').fill("2028")
        click(p, "Save and continue")
        p.locator('[name="skill"]').fill("Python")
        click(p, "Save and continue")
        p.locator('[name="project"]').fill("Backend lab")
        p.locator('[name="technologies"]').fill("Python")
        click(p, "Save and continue")
        click(p, "Back")
        click(p, "Save and continue")
        click(p, "Save and continue")
        p.locator('[name="track"]').fill("winter")
        p.locator('[name="start"]').fill("2027-01-01")
        p.locator('[name="confirmed"]').check()
        click(p, "Save and continue")
        p.locator('[name="target_roles"]').fill("Backend Development")
        p.locator('[name="cities"]').fill("Example City")
        click(p, "Save and continue")
        for _ in range(5):
            p.get_by_role("button", name="Confirm", exact=True).first.click()
            p.locator("#content:not([aria-busy])").wait_for()
        click(p, "Finish setup")
        expect(p.locator("#rail")).to_contain_text("100% complete")
        expect(p.locator("#content")).to_contain_text("Example Lab")
        click(p, "Review preparation")
        expect(p.locator("#content")).to_contain_text("Read-only review")
        click(p, "Integrations")
        expect(p.locator("#content")).to_contain_text("Optional")
        click(p, "Preferences")
        p.locator('[name="amount"]').fill("10000")
        p.locator('[name="currency"]').fill("INR")
        p.locator('[name="period"]').select_option("month")
        p.locator('[name="unknown_pay"]').select_option("review")
        click(p, "Save and see matches")
        expect(p.locator("#content")).to_contain_text("0 opportunities")
        click(p, "Needs review")
        expect(p.locator("#content")).to_contain_text("Example Lab")
        click(p, "Version history")
        p.get_by_role("button", name="Compare with current").first.click()
        expect(p.locator("#content")).to_contain_text("Earlier profile")
        click(p, "Education")
        p.get_by_role("button", name="Save and exit").click()
        p.locator("#workspace").wait_for(state="visible")
    with client(profiles, assistant_config={"storage_root": tmp_path}) as restart:
        value = restart.get("/api/v2/profile").json()
        assert value["onboarding"]["completed"] and value["onboarding"]["step"] == "education"
        assert value["windows"][0]["track"] == "winter" and value["associations"]
        assert value["preferences"]["target_roles"] == ["Backend Development"]
        assert value["preferences"]["cities"] == ["Example City"]
        assert value["preferences"]["amount"] == "10000.00"
        assert all(f["status"] == "confirmed" for f in value["facts"])


@pytest.mark.browser
def test_upload_correction_manual_review_and_rejection(profiles, tmp_path):
    with browser(profiles, tmp_path, 390, True) as p:
        click(p, "Upload résumé")
        p.locator('input[type="file"]').set_input_files(
            {
                "name": "example.docx",
                "mimeType": "application/octet-stream",
                "buffer": resume(lines=["Name: Alex Example", "Skills", "Pythn, Unwanted"]),
            }
        )
        click(p, "Extract for review")
        card = p.locator("section.card").filter(has_text="Pythn").first
        card.locator("input").fill("Python")
        card.get_by_role("button", name="Confirm", exact=True).click()
        p.locator("#content:not([aria-busy])").wait_for()
        p.locator("section.card").filter(has_text="Unwanted").first.get_by_role(
            "button", name="Reject"
        ).click()
        p.locator("#content:not([aria-busy])").wait_for()
        click(p, "Confirm")
        click(p, "Finish setup")
        assert profiles.read().onboarding.completed
        assert {f.value for f in profiles.read().facts if f.status == "confirmed"} == {
            "Alex Example",
            "Python",
        }


@pytest.mark.browser
def test_demo_and_resume_later(profiles, tmp_path):
    with browser(profiles, tmp_path, 1440, True) as p:
        click(p, "Explore demo")
        expect(p.locator("#rail")).to_contain_text("Synthetic demo")
        click(p, "Projects")
        p.reload()
        expect(p.locator("h1")).to_have_text("Projects")
        expect(p.locator("#content")).to_contain_text("Demo text classifier")
        click(p, "My matches")
        expect(p.locator("#content")).to_contain_text("Example Lab")


def test_tampered_private_blob_never_overwritten(profiles, tmp_path):
    raw = resume()
    with client(profiles, assistant_config={"storage_root": tmp_path}) as http:
        http.post("/api/v2/profile", json={})
        assert send(http, raw, 1).status_code == 200
        blob = next(tmp_path.iterdir())
        blob.write_bytes(b"changed synthetic bytes")
        assert send(http, raw, 2).status_code == 409
        assert blob.read_bytes() == b"changed synthetic bytes"
        assert profiles.read().version == 2


def test_filtered_local_conversation_and_company_registry(profiles, tmp_path, monkeypatch):
    from app.repositories.planning import state

    with client(profiles, assistant_config={"storage_root": tmp_path}) as http:
        workspace = http.app.state.assistant

        def no_inference(*args, **kwargs):
            pytest.fail("No model call belongs in local opportunity search")

        monkeypatch.setattr(workspace.intelligence, "run", no_inference)
        http.post("/api/v2/profile", json={})
        with profiles.sessions.begin() as s:
            row = state(s)
            row.data = {
                **row.data,
                "company_prospects": [
                    {"name": "Example Lab", "industry": "Software", "execution_ready": False}
                ],
            }
        v = http.put(
            "/api/v2/preferences",
            json={
                "expected_version": 1,
                "preferences": {"industries": ["Software"], "track": "winter"},
            },
        ).json()
        result = http.post("/api/v2/search", json={}).json()["items"][0]
        assert result["company_observed"] and "industry" in result["signals"]
        review = http.post(
            "/api/v2/preview", json={"key": result["key"], "expected_version": v["version"]}
        ).json()
        assert review["blockers"] == ["no_matching_preparation_policy"]
        answer = workspace.chat("Find internship links")
        assert answer["opportunities"] and not answer["external_action"]
        assert (
            http.put(
                "/api/v2/preferences",
                json={
                    "expected_version": v["version"],
                    "preferences": {"excluded_companies": ["Example Lab"]},
                },
            ).status_code
            == 200
        )
        assert not workspace.chat("Find internship links")["opportunities"]
        assert not legacy(profiles)["company_prospects"][0]["execution_ready"]


def test_profile_flag_is_denied_before_production_or_campaign_setup():
    for options in [{"production_review": True}, {"campaign_factory": lambda: None}]:
        with pytest.raises(ValueError, match="profiles_require_local_simulation"):
            create_dashboard(None, TOKEN, profiles_enabled=True, **options)
