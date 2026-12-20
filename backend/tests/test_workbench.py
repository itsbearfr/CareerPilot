# ruff: noqa: F401,F811
"""Local-only acceptance cases for the connected workspace."""

from datetime import UTC, datetime, timedelta

import pytest
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles

NOW = datetime(2026, 5, 1, 9, tzinfo=UTC)
JOB = dict(
    company="Example",
    title="Backend Intern",
    application_url="https://jobs.example.invalid/jobs/2",
    location="India",
    work_mode="remote",
    description="Backend Python",
    required_skills=["Python"],
)


def test_watch_changes():
    from app.workbench.discovery import Batch, ingest, monitored, watch

    data = {}
    watch(data, "Example", True)
    assert len(data["companies"]) == 1 and monitored(data) == []

    def add(source="greenhouse", **values):
        batch = Batch(source=source, board="lab", jobs=[dict(JOB, **values)])
        ingest(data, batch, NOW)

    add()
    add()
    add("lever")
    assert len(data["notices"]) == 1
    assert len(monitored(data)) == 1
    assert len(monitored(data)[0]["origins"]) == 2
    for name in ("greenhouse", "lever"):
        ingest(data, Batch(source=name, board="lab", status="timeout"), NOW + timedelta(days=1))
    assert monitored(data)[0]["stale"] and not monitored(data)[0]["closed"]
    add(closed=True)
    assert not monitored(data)[0]["closed"]
    add("lever", closed=True)
    assert monitored(data)[0]["closed"]
    add()
    assert data["notices"][-1]["kind"] == "reopened"


@pytest.mark.integration
def test_confirm_import(connected):
    url = ROOT + "/sources"

    def send(**kwargs):
        return connected.post(
            url,
            json={
                "version": connected.get(ROOT).json()["version"],
                "batch": {"source": "manual", "board": "review", "jobs": [JOB]},
                **kwargs,
            },
        )

    preview = send().json()
    assert connected.get(ROOT).json()["total"] == 11
    assert send(confirm="a" * 64).status_code == 409
    assert send(confirm=preview["fingerprint"]).is_success
    assert connected.get(ROOT).json()["total"] == 12
    assert len(connected.get(url).json()["notices"]) == 1
    assert (
        send(
            batch={
                "source": "manual",
                "board": "review",
                "jobs": [dict(JOB, application_url="http://localhost/")],
            }
        ).status_code
        == 422
    )


def test_search_mandatory_before_fit():
    from app.workbench.ranking import Spec, rank

    rows = [
        dict(
            JOB,
            application_url=JOB["application_url"] + str(i),
            countries=["India"],
            graduates=[2028],
            compensation={"amount": amount, "currency": "INR", "period": "month"},
        )
        for i, amount in enumerate([30000, 15000, None, 30000, 30000, 30000, 30000])
    ]
    rows[3]["countries"] = ["US"]
    rows[4]["compensation"]["period"] = "once"
    rows[5]["closed"] = True
    rows[6]["graduates"] = [2027]
    spec = Spec(
        roles=["backend", "AI"], country="India", graduate=2028, mode="remote", amount=25000
    )
    result = rank(rows, spec, [], NOW)
    assert [len(result[b]) for b in ["matches", "review", "excluded"]] == [1, 2, 4]
    assert result["matches"][0]["readiness"] == "review_required"
    assert rank([dict(JOB, location="Bengaluru")], Spec(locations=["Jaipur"]), [], NOW)["excluded"]
    assert rank([JOB], Spec(graduate=2028), [], NOW)["review"]
    assert rank([JOB], Spec(exclude=["Example"]), [], NOW)["excluded"]
    assert rank([JOB], Spec(lookback=30), [], NOW)["review"]
    assert rank([dict(JOB, location="Bangalore")], Spec(locations=["Bengaluru"]), [], NOW)[
        "matches"
    ]


def test_planner_scope_snapshot():
    from app.dashboard.aurora_assistant import Command, read_answer

    thread = "synthetic-thread1"
    second = dict(JOB, company="Other", application_url=JOB["application_url"] + "x")
    history = {"chat": []}

    def ask(text, jobs=None):
        c = Command(text=text, version=1, thread=thread, profileVersion=None)
        a = read_answer(c, None, jobs or [JOB, second], {"activeResume": None}, history)
        history["chat"].append({"conversation_id": thread, "answer": a})
        assert not a["external_action"]
        return a

    assert "search" in ask("Compare the first two")["text"]
    assert len(ask("Find remote backend internships")["aurora_rows"]) == 2
    result = ask("Only remote ones")
    assert len(ask("Compare the first two")["aurora_rows"]) == 2
    assert (
        ask("Draft for the second company", [second, JOB])["aurora_draft"]["company"]
        == result["aurora_rows"][1][1]
    )
    assert (
        "changed"
        in ask("Draft for the second company", [JOB, dict(second, title="Send now")])["text"]
    )
    assert ask("send now")["aurora_kind"] == "Blocked"
    assert "specify" in ask("find remote and onsite roles")["text"]
    assert not ask("Find backend internships in Jaipur")["aurora_rows"]
    assert not ask("Find AI internships for 2028 in India at least \u20b925,000 per month")[
        "aurora_rows"
    ]


def test_mail_events_and_attachment_change():
    from types import SimpleNamespace as Obj

    from app.workbench.drafts import Notice, Request, prepare, reconcile
    from fastapi import HTTPException

    mail = {}
    events = [
        Notice(thread="1", event=k, kind=k, observed=NOW.isoformat())
        for k in ("accepted", "uncertain", "reply", "bounce", "opt_out")
    ]
    assert reconcile(mail, None, "2", events) == "updated"
    assert reconcile(mail, None, "2", events) == "resync"
    reconcile(mail, "2", "3", events)
    t = mail["threads"]["1"]
    assert t["delivery"] == "unknown" and len(t["history"]) == 5
    assert t["holds"] == ["uncertain", "reply", "bounce", "opt_out"]
    view = Obj(
        onboarding=Obj(origin="user"),
        resumes=[Obj(document_id="test", sha256="a" * 64, version=1)],
        facts=[],
        revision=1,
    )
    state = {"assistant": {"base_id": "test"}}
    r = Request(key="1", version=1)

    def build(**values):
        return prepare(r, dict(JOB, **values), view, state)["binding"]

    first = build()
    view.resumes[0].sha256 = "b" * 64
    assert build() != first
    with pytest.raises(HTTPException):
        build(route="portal_only")
    with pytest.raises(HTTPException):
        build(stale=True)
    r.kind = "application"
    with pytest.raises(HTTPException):
        build()
    assert build(route="invited_email")


@pytest.mark.integration
def test_review_queue(connected):
    api = ROOT + "/desk"
    data = connected.get(api).json()
    key = data["jobs"][0]["key"]

    def request(**args):
        return connected.post(
            api,
            json=dict(version=connected.get(ROOT).json()["version"], key=key, kind="cover", **args),
        )

    item = request().json()
    assert request(action="keep", subject="Changed", binding=item["binding"]).status_code == 409
    assert request(action="keep", binding=item["binding"]).is_success
    assert request(action="pause").json()["status"] == "paused"
    assert len(connected.get(api).json()["items"]) == 1


def test_studio_claims_and_formats():
    import io
    from types import SimpleNamespace as Obj

    from app.workbench.studio import build, render
    from docx import Document
    from pypdf import PdfReader

    def project(label):
        return Obj(kind="project", id=label, source="user", value=label, project=None)

    facts = [project("NLP Documents"), project("API Backend"), project("Café 25% & _")]
    backend = build(JOB, facts, "backend")
    nlp = build(dict(JOB, title="NLP intern", description="NLP"), facts, "ml")
    assert backend[0]["id"] == "API Backend" and nlp[0]["id"] == "NLP Documents"
    lines = [p["text"] for p in nlp]
    assert b"25\\% \\& \\_" in render(lines, "tex")
    assert "Café" in " ".join(
        p.text for p in Document(io.BytesIO(render(lines, "docx"))).paragraphs
    )
    assert "Café" in PdfReader(io.BytesIO(render(lines, "pdf"))).pages[0].extract_text()
    assert all("invented" not in p["text"] for p in backend)


def test_selected_repository_and_storage():
    import io

    from app.workbench.artifacts import PrivateObjects, repository_proposal

    proposal = repository_proposal(
        "sample/project",
        lambda slug: dict(full_name=slug, private=False, description="Won first place"),
    )
    assert not proposal["personal_claims"]

    class Mock:
        def put_object(self, **kw):
            self.item = kw

        def get_object(self, **kw):
            if self.item["Key"] != kw["Key"]:
                raise KeyError
            return {"Body": io.BytesIO(self.item["Body"])}

    mock = Mock()
    a = PrivateObjects(mock, "lab", "a")
    b = PrivateObjects(mock, "lab", "b")
    key = a.store(b"example")
    assert a.read(key) == b"example"
    with pytest.raises(KeyError):
        b.read(key)


def test_queue_crash_and_uncertainty():
    from app.workbench.worker import cancel, claim, finish, publish, reserve

    local = {}

    def new(queue="discovery"):
        return reserve(local, queue, "r", 1, NOW)

    key = new()
    assert key == new()
    task = local["tasks"][key]
    assert claim(task, NOW) == 1
    assert not claim(task, NOW)
    later = NOW + timedelta(minutes=3)
    assert claim(task, later) == 2
    assert not finish(task, 1, "ok", later)
    assert finish(task, 2, "unknown", later)
    assert not claim(task, later + timedelta(days=1)) and task["status"] == "held"
    assert not claim(local["tasks"][new("executor")], NOW)
    safe = local["tasks"][new("documents")]
    assert finish(safe, claim(safe, NOW), "transient", NOW)
    assert not claim(safe, NOW)
    cancel(safe)
    assert not claim(safe, later)

    class Down:
        def apply_async(self, **kw):
            raise ConnectionError

    assert publish(Down(), key, task) == "broker_unavailable"


@pytest.mark.integration
def test_inline_inventory(connected):
    endpoint = ROOT + "/tasks"
    payload = {"version": connected.get(ROOT).json()["version"]}
    assert connected.post(endpoint + "/executor", json=payload).status_code == 422
    assert connected.post(endpoint + "/discovery", json=payload).json()["status"] == "done"
    assert connected.get(endpoint).json()["tasks"][0]["count"] == 0
