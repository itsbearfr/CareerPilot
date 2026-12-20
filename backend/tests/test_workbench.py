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
    combined = ask("Compare the first two, then prepare a CV for the second.", [second, JOB])
    assert "Confirm profile" in combined["text"]
    assert combined["aurora_context"]["kind"] == "role"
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


EXAMPLE = (
    "Every weekday at 8 AM India time, find remote AI and backend internships open to "
    "students in India graduating in 2028. Require at least \u20b925,000 per month. "
    "Exclude companies I contacted in the last 30 days. Prepare drafts for my best "
    "five matches and let me review them."
)


def test_inactive_builder():
    from app.workbench.rules import compile_request, next_due, occurrence, simulate
    from fastapi import HTTPException

    rule = compile_request(EXAMPLE)
    assert (
        rule.zone,
        rule.hour,
        rule.spec.amount,
        rule.spec.lookback,
        rule.spec.country,
        rule.spec.graduate,
        rule.capacity,
    ) == ("Asia/Kolkata", 8, 25000, 30, "India", 2028, 5)
    due = next_due(rule, NOW)
    assert due == datetime(2026, 5, 4, 2, 30, tzinfo=UTC)
    jobs = [
        dict(
            JOB,
            company="Company" + str(i),
            application_url=JOB["application_url"] + str(i),
            graduates=[2028],
            countries=["India"],
            compensation=dict(currency="INR", amount=30000 if i else None, period="month"),
        )
        for i in range(9)
    ]
    held = simulate(rule, jobs, None, {}, NOW)
    assert not held["content"] and held["history_missing"]
    result = simulate(rule, jobs, None, {}, NOW, {"company1": NOW})
    assert len(result["content"]) == 5 and result["sends"] == 0
    assert result["review"] and result["excluded"]
    local = {
        "rules": {
            "r": dict(
                rule=rule.model_dump(),
                status="inactive",
                revision=1,
                created=NOW.isoformat(),
                expires=(NOW + timedelta(days=10)).isoformat(),
            )
        }
    }
    first = occurrence(local, "r", 1, due, due, lambda: result)
    assert first == occurrence(local, "r", 1, due, due, lambda: pytest.fail("replayed"))
    assert len(local["runs"]) == 1
    local["rules"]["r"]["status"] = "paused"
    with pytest.raises(HTTPException):
        occurrence(local, "r", 1, due, due, lambda: result)
    with pytest.raises(ValueError):
        compile_request(EXAMPLE + " Send them now.")


@pytest.mark.integration
def test_rule_review(connected):
    path = ROOT + "/rules"

    def post(action, **kwargs):
        return connected.post(
            path, json=dict(version=connected.get(ROOT).json()["version"], action=action, **kwargs)
        )

    rule = post("compile", prompt=EXAMPLE).json()
    stamp = post("preview", rule=rule).json()["stamp"]
    assert post("save", rule=dict(rule, hour=9), stamp=stamp).status_code == 409
    assert post("save", rule=rule, stamp=stamp).json()["status"] == "inactive"
    uid = next(iter(connected.get(path).json()["rules"]))
    assert post("simulate", uid=uid).json()["sends"] == 0
    post("pause", uid=uid)
    assert post("simulate", uid=uid).status_code == 409


def test_analytics_and_calendar():
    from app.workbench.insights import Reminder, event, ical, outcomes

    rows = [
        dict(id=i, kind=kind, thread="r", at=NOW + timedelta(hours=i), related=True)
        for i, kind in enumerate(
            ["enquiry", "followup", "followup", "auto", "human", "bounce", "interview"]
        )
    ]
    report = outcomes(
        [*rows, rows[-1], dict(rows[4], id=9, related=False)], NOW, NOW + timedelta(days=1)
    )
    assert report["counts"]["followup"] == 2 and report["counts"]["interview"] == 1
    assert (
        report["counts"]["bounce"] == 1
        and report["counts"]["human"] == 1
        and report["median_hours"] == 4
    )
    note = Reminder(version=1, title="Lab, planning", kind="interview", excerpt="next Thursday")
    assert event(note)["at"] is None
    note.excerpt = "Meet 2026-05-01T17:00+05:30"
    cal = ical([event(note)] * 2, NOW)
    assert cal.count("BEGIN:VEVENT") == 1 and "T113000Z" in cal


@pytest.mark.integration
def test_insight_api(connected):
    for _ in range(2):
        version = connected.get(ROOT).json()["version"]
        assert connected.post(
            ROOT + "/reminders",
            json=dict(
                version=version, kind="interview", title="Synthetic", excerpt="2027-05-01T09:00Z"
            ),
        ).is_success
    data = connected.get(ROOT + "/insights").json()
    assert len([e for e in data["events"] if e["title"] == "Synthetic"]) == 1
    assert "BEGIN:VEVENT" in connected.get(ROOT + "/events.ics").text


def test_evaluation_and_health():
    import json

    from app.workbench.benchmark import metrics, offline_weight, validate
    from app.workbench.health import health

    item = dict(eligible=True, text="test", relevance=3)
    assert metrics([item, dict(item, eligible=False)], [0, 1])["hard_conflicts"] == 0
    with pytest.raises(ValueError):
        validate([dict(split=split, jobs=[item]) for split in ("development", "held_out")])
    assert offline_weight([]) is None
    assert "sentinel" not in json.dumps(
        health({"workbench": {"sources": {"sentinel": {"status": "timeout"}}}}, NOW)
    )


def test_accounts():
    from app.workbench.accounts import KINDS, Accounts, Principal

    sessions = {k: Principal(k, "team") for k in ("first", "second")}
    memberships = set(sessions.values())
    with pytest.raises(PermissionError):
        Accounts(sessions.get, memberships).read("first", "chat", "one")
    repo = Accounts(sessions.get, memberships, enabled=True)
    for kind in KINDS:
        repo.store("first", kind, "one", b"first")
        assert repo.read("second", kind, "one") is None
        repo.store("second", kind, "one", b"second")
        assert repo.read("first", kind, "one") == b"first"
    repo.store("first", "tasks", "unique", {"search": "one"})
    assert repo.run("first", "unique") == b"first"
    with pytest.raises(PermissionError):
        repo.run("second", "unique")
    with pytest.raises(PermissionError):
        repo.legacy("second", lambda: None)
    repo.store("first", "documents", "hidden", b"a")
    with pytest.raises(FileNotFoundError):
        repo.download("second", "hidden")
    assert list(repo.stream("second")) == [b"second"]
    memberships.remove(sessions["first"])
    with pytest.raises(PermissionError):
        repo.download("first", "hidden")


def test_extension_package():
    import io
    import json
    import zipfile
    from pathlib import Path

    folder = Path(__file__).resolve().parents[2] / "extension"
    with zipfile.ZipFile(io.BytesIO(), "w") as package:
        for name in ["capture.html", "manifest.json", "popup.mjs", "logic.mjs"]:
            package.write(folder / name, name)
        assert package.testzip() is None
        manifest = json.loads(package.read("manifest.json"))
        assert manifest["permissions"] == ["activeTab", "scripting"]
        assert "host_permissions" not in manifest
        assert manifest["action"]["default_popup"] in package.namelist()


def test_referrals():
    from app.workbench.referrals import Referral, change
    from fastapi import HTTPException

    local = {}
    req = Referral(
        action="record", version=1, company="Example", alias="Contact", reference="explicit request"
    )
    with pytest.raises(HTTPException):
        change(local, req, NOW)
    req.consent = True
    req.key = change(local, req, NOW)["key"]
    req.action = "draft"
    assert "Example" in change(local, req, NOW)["body"]
    req.action = "opt_out"
    assert not change(local, req, NOW)["body"]
    req.action = "draft"
    with pytest.raises(HTTPException):
        change(local, req, NOW)


@pytest.mark.integration
def test_watch_enquiry_without_job(connected):
    desk = ROOT + "/desk"

    def ver():
        return connected.get(ROOT).json()["version"]

    n = connected.get(ROOT).json()["total"]
    assert connected.put(
        ROOT + "/watch", json=dict(version=ver(), company="Studio B", enabled=True)
    ).is_success
    key = connected.get(desk).json()["jobs"][-1]["key"]
    assert key.startswith("watch-")

    def draft(**params):
        return connected.post(desk, json=dict(version=ver(), key=key, **params))

    assert draft(kind="application").status_code == 422
    item = draft().json()
    assert draft(binding=item["binding"], action="keep").is_success
    assert connected.get(ROOT).json()["total"] == n
    assert item["route"] == "company" and "vacancy" in item["holds"][0]


def test_mock_recovery_and_consent():
    from app.workbench.optional import calendar_preview, monitor

    class Fake:
        def renew(self):
            return (NOW + timedelta(days=3)).isoformat()

        def history(self, cursor):
            return {"expired": True}

        def recover(self):
            return dict(
                complete=True,
                cursor="7",
                events=[dict(event="1", thread="2", kind="reply", observed=NOW.isoformat())],
            )

        def preview(self, payload):
            return "validated"

    client = Fake()
    data = {}
    assert monitor(data, None, NOW, read_granted=False) == "unknown"
    for _ in range(2):
        assert monitor(data, client, NOW, read_granted=True) == "current"
    assert len(data["threads"]["2"]["history"]) == 1
    item = dict(id="abc", kind="interview", at=NOW.isoformat(), title="Interview")
    assert calendar_preview(item, data, scope="a", consented=False, client=None) == "held"
    assert calendar_preview(item, data, scope="a", consented=True, client=client) == "previewed"
    assert calendar_preview(item, data, scope="a", consented=True, client=None) == "previewed"


def test_local_retrieval_and_tool_contracts(monkeypatch):
    from app.dashboard.aurora_assistant import Command, read_answer
    from app.workbench import ranking
    from fastapi import HTTPException

    monkeypatch.setattr(ranking, "available", lambda: ["minilm", "hybrid"])

    class Local:
        def compare(self, q, docs):
            return [0.7] * len(docs)

    monkeypatch.setattr(ranking, "model", Local)
    assert ranking.retrieval(["x"], "x", "hybrid") == pytest.approx([0.94])
    monkeypatch.setattr(Local, "compare", lambda *_: [])
    with pytest.raises(HTTPException):
        ranking.retrieval(["x"], "x", "minilm")

    def ask(q):
        return read_answer(
            Command(text=q, thread="synthetic-thread1", version=1, profileVersion=None),
            None,
            [],
            {},
            {},
        )

    assert ask(EXAMPLE)["local_tool"]["tool"] == "rule_preview"
    assert ask("Show saved searches")["local_tool"]["tool"] == "saved_searches"
    assert ask("Pause my rule")["external_action"] is False


@pytest.mark.integration
def test_persistent_membership_ownership(profiles):
    from app.repositories.planning import PlanningState
    from app.workbench.accounts import KINDS, DurableAccounts, Principal

    sessions = {k: Principal(k, "team") for k in ("one", "two")}
    members = set(sessions.values())

    def create():
        return DurableAccounts(sessions.get, members, profiles.sessions, enabled=True)

    first = create()
    for kind in KINDS:
        first.store("one", kind, "guess", b"bytes" if kind == "documents" else {"test": 1})
    first.store("one", "tasks", "lookup", {"search": "guess"})
    second = create()
    assert second.run("one", "lookup") == {"test": 1}
    assert second.download("one", "guess") == b"bytes"
    assert list(second.stream("one")) == [{"test": 1}]
    for kind in KINDS:
        assert second.read("two", kind, "guess") is None
    second.store("two", "documents", "guess", b"new")
    assert first.download("one", "guess") == b"bytes"
    assert list(second.stream("two")) == []
    with pytest.raises(PermissionError):
        second.run("two", "lookup")
    members.remove(sessions["one"])
    with pytest.raises(PermissionError):
        first.download("one", "guess")
    with profiles.sessions() as s:
        assert s.get(PlanningState, "operator") is None


@pytest.mark.integration
def test_competing_inventory_consumers(profiles):
    from concurrent.futures import ThreadPoolExecutor

    from app.workbench.common import clock
    from app.workbench.worker import locked, reserve, run

    sessions = profiles.sessions
    with locked(sessions) as local:
        key = reserve(local, "discovery", "same", 2, clock())
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: run(sessions, key, 2), range(2)))
    assert "done" in outcomes
    assert run(sessions, key, 1) == "obsolete"
    with locked(sessions) as local:
        assert local["tasks"][key]["attempts"] == 1
        assert local["tasks"][key]["status"] == "done"
