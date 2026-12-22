"""Real project review and private artifacts in isolated synthetic workspaces."""

# ruff: noqa: F401,F811
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from uuid import uuid4

import pytest
from app.workbench.samples import seed
from test_application_postgres import db
from test_aurora_connected import ROOT, connected
from test_browser_worker import browser_db
from test_candidate_profiles import profiles
from test_profile_onboarding import resume
from test_r8_evidence import stage

pytestmark = pytest.mark.integration
EXPORT = ROOT + "/studio/export"
DRAFT = ROOT + "/studio/draft"


def setup(c, tmp_path):
    c.app.state.assistant.root = tmp_path
    v = seed(c)
    raw = resume("pdf")
    src = stage(c, raw).json()
    c.post(
        ROOT + "/studio/library/review",
        json=dict(
            expected_version=v["version"],
            source=src["source"],
            approveBase=True,
            entries=[dict(kind="full_name", value="Ana Example", decision="confirm")],
        ),
    ).raise_for_status()
    args = dict(pasted="Required: FastAPI, SQL")
    page = c.post(DRAFT, json=args).json()
    result = c.post(
        DRAFT, json=dict(**args, binding=page["binding"], choices=page["choices"], action="save")
    )
    result.raise_for_status()
    return result.json()


def test_export_once(connected, tmp_path):
    c = connected
    saved = setup(c, tmp_path)
    args = dict(version=saved["id"], binding=saved["page"]["binding"])

    def send(_):
        res = c.post(EXPORT, json=args)
        assert res.status_code == 200
        return res.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(send, [1, 2])
    assert a == b
    assert c.post(EXPORT, json={**args, "binding": "a" * 64}).status_code == 409
    assert c.post(EXPORT, json={**args, "version": "b" * 64}).status_code == 409
    for fmt in ("pdf", "docx", "tex", "txt"):
        doc = c.get(EXPORT + "/" + saved["id"] + "/" + fmt)
        assert (
            doc.status_code == 200 and sha256(doc.content).hexdigest() == a["files"][fmt]["sha256"]
        )
    assert c.get(EXPORT + "/" + "a" * 64 + "/pdf").status_code == 409


def test_interrupted_and_corrupt(connected, tmp_path, monkeypatch):
    from app.workbench import exports

    c = connected
    saved = setup(c, tmp_path)
    args = dict(version=saved["id"], binding=saved["page"]["binding"])
    real = exports.finalize

    def interrupt(root, raw, fmt):
        if fmt == "docx":
            raise OSError("interrupted")
        return real(root, raw, fmt)

    with monkeypatch.context() as patch:
        patch.setattr(exports, "finalize", interrupt)
        assert c.post(EXPORT, json=args).status_code == 500
    assert c.get(EXPORT).json()["versions"] == []
    assert c.get(EXPORT + "/" + saved["id"] + "/pdf").status_code == 409
    assert not list(tmp_path.glob("tmp*"))
    published = c.post(EXPORT, json=args).json()
    key = published["files"]["pdf"]["sha256"]
    path = tmp_path / (key + ".pdf")
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + b"x")
    assert c.post(EXPORT, json=args).status_code == 409
    assert c.get(EXPORT + "/" + saved["id"] + "/pdf").status_code == 409
    assert c.get("/api/product/assistant/download/" + key + "/original").status_code >= 400
    assert path.read_bytes() != raw


def test_approved_application_history(connected, tmp_path, db, monkeypatch):
    from copy import deepcopy
    from datetime import UTC, datetime

    from app.applications.fixtures import scenario
    from app.applications.service import Command, create_application, execute
    from app.models import (
        Application,
        ApplicationAttempt,
        ApplicationHistory,
        CommunicationOutbox,
        QueueOutbox,
    )
    from sqlalchemy import func, select

    now = datetime(2026, 12, 22, 8, tzinfo=UTC)
    c = connected
    saved = setup(c, tmp_path)
    # Register a distinct original before creating a package.
    v = c.get("/api/v2/profile").json()
    raw = resume("pdf", ["Fictional second student document for testing original attachments"])
    doc = stage(c, raw).json()["source"]
    c.post(
        ROOT + "/studio/library/review",
        json=dict(expected_version=v["version"], source=doc, approveBase=True),
    ).raise_for_status()
    assert c.get("/api/v2/profile").json()["resumes"][1]["sha256"] == doc
    data, prep = scenario(now)
    prep.resumes[0].version = "cv-v2"
    prep.resumes[0].sha256 = doc
    prep.resumes[0].asset_ref = "sandbox://resumes/" + doc + ".pdf"
    with db.begin() as s:
        row = create_application(s, data, "studio-app", now)
        for action in ("transition", "prepare", "approve"):
            extra = {
                "transition": dict(target="evaluating"),
                "prepare": dict(preparation=prep),
                "approve": dict(package_hash=row["package_hash"]),
            }[action]
            cmd = Command(
                event_id=str(uuid4()),
                expected_version=row["version"],
                actor="careerpilot" if action == "prepare" else "manual",
                action=action,
                **extra,
            )
            row = execute(s, row["application_id"], cmd, now)
    assert row["resume_version"] == "cv-v2" and row["status"] == "approved"

    def snapshot():
        with db() as s:
            a = s.get(Application, row["application_id"])
            return (
                deepcopy(a.package),
                a.approved_hash,
                a.version,
                [
                    r.result
                    for r in s.scalars(
                        select(ApplicationHistory).order_by(ApplicationHistory.version)
                    )
                ],
                [
                    s.scalar(select(func.count()).select_from(t))
                    for t in (QueueOutbox, CommunicationOutbox, ApplicationAttempt)
                ],
                (tmp_path / (doc + ".pdf")).read_bytes(),
            )

    before = snapshot()
    assert (
        before[0]["resume"]["sha256"] == doc
        and before[-1] == raw
        and before[1] == row["package_hash"]
    )
    assert (
        c.post(EXPORT, json=dict(version=saved["id"], binding=saved["page"]["binding"])).status_code
        == 409
    )
    for preset in ("backend", "ai"):
        args = dict(preset=preset, pasted="Required: Python")
        page = c.post(DRAFT, json=args).json()
        item = c.post(
            DRAFT,
            json=dict(**args, action="save", binding=page["binding"], choices=page["choices"]),
        ).json()
        out = c.post(EXPORT, json=dict(version=item["id"], binding=page["binding"]))
        assert out.status_code == 200
        for _ in range(2):
            assert c.get(EXPORT + "/" + item["id"] + "/pdf").status_code == 200
            assert snapshot() == before
    assert c.post(DRAFT, json=dict(action="restore", previous=item["id"])).status_code == 200
    assert any(
        a["sha256"] == doc and a["package"] == row["package_hash"]
        for a in c.get(EXPORT).json()["attachments"]
    )
    v = c.get("/api/v2/profile").json()
    c.post(
        ROOT + "/studio/library/review",
        json=dict(
            expected_version=v["version"], source=v["resumes"][0]["sha256"], approveBase=True
        ),
    ).raise_for_status()
    monkeypatch.setenv("CAREERPILOT_AURORA_STUDIO", "0")
    assert c.post(EXPORT, json=dict(version=item["id"], binding=page["binding"])).status_code == 404
    assert c.get(EXPORT + "/" + item["id"] + "/pdf").status_code == 200
    assert c.get("/api/product/assistant/download/" + doc + "/original").content == raw
    assert snapshot() == before


def test_disabled_private_object_adapter(monkeypatch):
    from io import BytesIO

    from app.workbench.exports import PrivateObjects
    from fastapi import HTTPException

    calls = []

    class Storage:
        def put_object(self, **kw):
            assert kw["ACL"] == "private" and kw["IfNoneMatch"] == "*"
            assert kw["Key"].startswith("private/") and "student" not in kw["Key"]
            calls.append(kw)

        def get_object(self, **kw):
            assert kw["Key"] == calls[0]["Key"]
            return dict(Body=BytesIO(calls[0]["Body"]))

    entry = dict(sha256=sha256(b"data").hexdigest(), size=4)
    scope = "student-a"
    now = 1
    objects = PrivateObjects(Storage(), "fake", scope, 2, lambda: scope, lambda: now)
    with pytest.raises(HTTPException):
        objects.put(entry, b"data")
    assert not calls
    monkeypatch.setenv("CAREERPILOT_STUDIO_PRIVATE_OBJECTS", "1")
    objects.put(entry, b"data")
    assert objects.get(entry) == b"data"
    calls[0]["Body"] = b"bad!"
    with pytest.raises(HTTPException):
        objects.get(entry)
    scope = "student-b"
    with pytest.raises(HTTPException):
        objects.get(entry)
    with pytest.raises(HTTPException):
        objects.put(entry, b"data")
    scope = "student-a"
    now = 2
    with pytest.raises(HTTPException):
        objects.get(entry)
    assert len(calls) == 1


@pytest.mark.parametrize("value", ["🔐", "C:\\private\\copy", "token=synthetic", "a" * 64])
def test_block_private_or_unsupported(value):
    from app.workbench.formats import render
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        render([dict(style="line", text=value)])
