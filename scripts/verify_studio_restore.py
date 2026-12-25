"""Restore approved versions into an isolated application and test read authority."""

import re
import shutil
import tempfile
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

from benchmark_ingestion import evidence_root, initialize
from board_smoke import API
from evaluate_automations import protect
from rehearse_student import capture, restore_records
from student_identity import flags, grant, host_for, login, offline, space
from studio_handoff import DRAFT, EXPORT, approve_draft
from verify_occurrences import bind
from verify_studio import verify
from workbench_demo import cluster

LINK = "https://example.invalid/project/a"
LIB = API + "/studio/library"


def inspect(c, manifest, base):
    uid = manifest["version"]
    assert manifest["base"]["sha256"] == base
    draft = c.post(DRAFT, json=dict(action="reopen", previous=uid))
    draft.raise_for_status()
    blocks = draft.json()["page"]["blocks"]
    payload = {}
    for fmt, meta in manifest["files"].items():
        response = c.get(f"{EXPORT}/{uid}/{fmt}")
        response.raise_for_status()
        raw = response.content
        assert sha256(raw).hexdigest() == meta["sha256"] and len(raw) == meta["size"]
        payload[fmt] = raw
    assert set(payload) == {"pdf", "txt", "tex", "docx"}
    assert verify(blocks, payload) == 1
    links = re.findall(r"\\href\{([a-f0-9]+)\}", payload["tex"].decode())
    assert [bytes.fromhex(v).decode() for v in links] == [LINK]
    assert payload["txt"].decode().count(LINK) == 1
    return payload


def project(c, contribution, replaces=None):
    profile = c.get(LIB).json()["profile"]
    entry = dict(
        kind="project",
        value="Example search",
        scope="Prototype",
        decision="confirm",
        contribution=contribution,
        links=[LINK],
        replaces=replaces,
    )
    data = dict(expected_version=profile["version"], entries=[entry])
    for invalid in ["http://example.invalid", "https://token@example.invalid/path"]:
        res = c.post(LIB + "/review", json=data | {"entries": [entry | {"links": [invalid]}]})
        assert res.status_code == 422
    response = c.post(LIB + "/review", json=data)
    response.raise_for_status()
    facts = c.get(LIB).json()["profile"]["facts"]
    (current,) = [v for v in facts if v["value"] == entry["value"] and v["status"] == "confirmed"]
    assert current["project"]["links"] == [LINK]
    return current["id"]


def main():
    private = initialize()
    flags()
    net = []
    offline(net)
    from app.dashboard.student import FixtureIssuer
    from sqlalchemy import create_engine

    out = evidence_root(private, "studio-recovery") / "reviewed"
    out.mkdir(parents=True, exist_ok=True)
    with space(private, 66, interrupt=True) as source:
        grant(source, "Author")
        with ExitStack() as stack:
            host, (app,) = host_for([source], [], FixtureIssuer())
            c = login(stack, host, "Author", source[1])
            lab, access = bind(source, app, c.cookies.get("cp_local"))
            base = protect(c, app, access, "history")
            original = project(c, "I implemented Python text extraction")
            ai = approve_draft(c, "ai")
            before = inspect(c, ai, base)
            revised = project(
                c, "I implemented Python extraction and tested SQL indexing", original
            )
            assert revised != original
            backend = approve_draft(c, "backend")
            after = inspect(c, backend, base)
            assert before["txt"] != after["txt"] and b"SQL indexing" not in before["txt"]
            assert b"SQL indexing" in after["txt"] and before == inspect(c, ai, base)
            assert not lab.transport.calls
            for manifest, payload in [(ai, before), (backend, after)]:
                for fmt, raw in payload.items():
                    (out / (manifest["preset"] + "." + fmt)).write_bytes(raw)
        snapshot = capture(source)
        with tempfile.TemporaryDirectory(dir=private, prefix="ingestion-studio-") as name:
            folder = Path(name).resolve()
            assert folder.parent == private
            with cluster(folder, 45597) as url, ExitStack() as stack:
                engine = create_engine(url, hide_parameters=True)
                stack.callback(engine.dispose)
                target = engine, source[1], folder
                restore_records(source, target, url)
                shutil.copytree(source[2] / "documents", folder / "documents")
                assert capture(target) == snapshot
                host, _ = host_for([target], [], FixtureIssuer())
                c = login(stack, host, "Author", target[1])
                assert inspect(c, ai, base) == before
                grant(target, "Author", "removed")
                for version in [ai, backend]:
                    for fmt in before:
                        assert c.get(f"{EXPORT}/{version['version']}/{fmt}").status_code == 401
                grant(target, "Author")
                assert c.get(EXPORT).status_code == 401
                fresh = login(stack, host, "Author", target[1])
                assert inspect(fresh, ai, base) == before and inspect(fresh, backend, base) == after
                assert fresh.get(LIB).json()["base"] == base
                print(
                    len(snapshot[0]),
                    "tables",
                    len(snapshot[1]),
                    "files. Both revisions, all eight downloads and links matched.",
                )
    assert not net
    print("Eight revoked downloads denied. Zero external attempts.")


if __name__ == "__main__":
    main()
