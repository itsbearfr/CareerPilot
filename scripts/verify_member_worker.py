"""Independent standalone worker rehearsal. No broker, machine credential or browser in child."""

import json
import os
import subprocess
import sys
import sysconfig
import time
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from hashlib import sha256

from benchmark_ingestion import initialize
from board_smoke import API
from evaluate_automations import fixture, judge, observe, plan, protect, record, seed_history
from student_identity import flags, grant, host_for, login, offline, space
from verify_occurrences import DUE, ROOT, bind, created, event, listener, qualify, race
from workbench_demo import ROOT as BASE


class Consumer:
    def __init__(self, stack, t, rows, barrier="", when=DUE):
        from app.dashboard.ownership import namespace

        engine, user, folder = t
        self.owner = namespace(user)
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "SYSTEMROOT",
                "WINDIR",
                "PATH",
                "PATHEXT",
                "COMSPEC",
                "TEMP",
                "TMP",
                "USERPROFILE",
                "LOCALAPPDATA",
                "APPDATA",
                "PROGRAMDATA",
                "SYSTEMDRIVE",
                "NUMBER_OF_PROCESSORS",
                "PROCESSOR_ARCHITECTURE",
            }
        }
        env.update(
            PYTHONPATH=os.pathsep.join([str(BASE / "backend"), sysconfig.get_path("purelib")]),
            PYTHONUTF8="1",
            CAREERPILOT_STUDENT_LAB="1",
            CAREERPILOT_LOCAL_JOBS="process",
            CAREERPILOT_AUTOMATIONS="1",
            CAREERPILOT_REPORTS="1",
            CAREERPILOT_AGENDA="1",
            CAREERPILOT_PREPARATION="1",
        )
        self.proc = subprocess.Popen(
            [
                getattr(sys, "_base_executable", sys.executable),
                "-S",
                "-B",
                "-m",
                "app.workbench.local_worker",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        stack.callback(self.close)
        config = dict(
            database=engine.url.render_as_string(hide_password=False),
            space=[user.account, user.workspace],
            root=str(folder),
            catalogue=rows,
            at=when.isoformat(),
            observe=barrier,
        )
        self.submit(config)
        assert self.result() == "ready" and self.proc.pid != os.getpid()
        print("Independent process", self.proc.pid, barrier or "normal", flush=True)

    def submit(self, body):
        self.proc.stdin.write(json.dumps(body).encode() + b"\n")
        self.proc.stdin.flush()

    def result(self):
        line = self.proc.stdout.readline()
        assert line, ("worker exit", self.proc.poll())
        result = json.loads(line)
        assert result["pid"] == self.proc.pid and not result.get("external")
        return result["state"]

    def run(self, key, lane="discovery", revision=1, **extra):
        self.submit({**dict(id=key, revision=revision, queue=lane, scope=self.owner), **extra})
        return self.result()

    def release(self):
        self.proc.stdin.write(b"release\n")
        self.proc.stdin.flush()
        return self.result()

    def stop(self):
        assert self.proc.poll() is None
        self.proc.terminate()
        self.proc.wait(timeout=15)

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.stop()
            raise
        finally:
            self.proc.stdout.close()


def start(stack, targets, rows):
    from app.dashboard.student import FixtureIssuer

    host, apps = host_for(targets, rows, FixtureIssuer())
    members = []
    for i, t in enumerate(targets):
        name = "learner" + str(i)
        grant(t, name)
        c = login(stack, host, name, t[1])
        lab, access = bind(t, apps[i], c.cookies.get("cp_local"))
        apps[i].state.report_lab = lab
        apps[i].state.agenda_clock = lambda lab=lab: lab.now
        doc = protect(c, apps[i], access, str(i))
        seed_history(t, rows)
        members.append(dict(c=c, app=apps[i], access=access, lab=lab, doc=doc))
    return members


def manual(c, rule):
    saved = created(c, rule)
    response = c.post(ROOT + "/simulate", json=event(saved))
    response.raise_for_status()
    return saved, response.json()


def export(c, child, root):
    from studio_handoff import DRAFT, EXPORT

    args = dict(preset="backend", pasted="Required: Python, SQL")
    proposal = c.post(DRAFT, json=args)
    proposal.raise_for_status()
    page = proposal.json()
    saved = c.post(
        DRAFT, json=dict(**args, action="save", binding=page["binding"], choices=page["choices"])
    )
    saved.raise_for_status()
    key = saved.json()["id"]
    res = c.post(API + "/jobs/documents", json=dict(version=key, binding=page["binding"]))
    res.raise_for_status()
    job = res.json()["id"]
    assert child.run(job, "documents") == "done"
    assert child.run(job, "documents") == "done"
    [entry] = c.get(EXPORT).json()["versions"]
    path = EXPORT + "/" + key + "/pdf"
    blob = c.get(path).content
    assert sha256(blob).hexdigest() == entry["files"]["pdf"]["sha256"]
    generated = root / (entry["files"]["pdf"]["sha256"] + ".pdf")
    assert generated.resolve().parent == root and generated.read_bytes() == blob
    try:
        generated.write_bytes(blob[:16])
        assert not c.get(path).is_success
    finally:
        generated.write_bytes(blob)
    assert c.get(path).content == blob
    print("Export, replay, incomplete artifact refusal and PDF checksum passed", flush=True)


def job(c, k):
    response = c.get(API + "/jobs/" + k)
    if response.is_success:
        assert response.headers["X-Job-Correlation"] == response.json()["correlation"]
    return response.json()


def outcomes(m, rows, rid):
    c = m["c"]
    observed = observe(c, rid, rows, False)
    judge(observed)
    r = record(c, rid)
    assert len(set(r["outputs"])) == 5 and r["digest"]["events"] == {"unsent": 5}
    print("Five", observed["drafts"], "items", [v[:10] for v in r["outputs"]], flush=True)
    return r


def proof(private):
    from app.workbench import occurrences
    from sqlalchemy.orm import Session

    net = []
    offline(net)
    rows = fixture()
    with ExitStack() as stack:
        t, u = [stack.enter_context(space(private, i)) for i in (2, 3)]
        m, other = start(stack, [t, u], rows)
        c = m["c"]
        rule = plan(c)
        saved = created(c, rule)
        qualify(m["app"], m["access"], saved)
        m["lab"].now = other["lab"].now = DUE
        with listener(m["app"], m["access"], port=8052) as post:
            responses = race(lambda _: post(event(saved)))
            assert sum(not r["replay"] for r in responses) == 1
            assert len({r["run"] for r in responses}) == len({r["job"] for r in responses}) == 1
        rid = responses[0]["run"]
        key = responses[0]["job"]
        assert job(c, key)["attempts"] == 0
        a = Consumer(stack, t, rows)
        b = Consumer(stack, t, rows)
        foreign = Consumer(stack, u, rows)
        assert (
            a.run(key, revision=2)
            == a.run(key, "documents")
            == foreign.run(key)
            == a.run(key, scope=foreign.owner)
            == "denied"
        )
        assert job(c, key)["attempts"] == 0
        result = race(lambda i: [a, b][i].run(key), 2)
        assert "done" in result, result
        assert b.run(key) == "done" and job(c, key)["attempts"] == 1
        outcomes(m, rows, rid)
        print("4 triggers, one occurrence, race", result, "attempt 1", flush=True)

        def copy_run(target, worker):
            saved, ids = manual(target["c"], rule)
            outcome = worker.run(ids["job"])
            assert outcome == "barrier", outcome
            return saved, ids

        def read(ids):
            with occurrences.member(m["app"], m["access"]), Session(t[0]) as s:
                return occurrences.fetch(s, ids["run"]).data

        ending = Consumer(stack, t, rows, "done")
        _, ack = copy_run(m, ending)
        ending.stop()
        assert b.run(ack["job"]) == "done" and job(c, ack["job"])["attempts"] == 1
        outcomes(m, rows, ack["run"])
        for action in ("cancel", "pause", "change", "expire"):
            current, ids = manual(c, rule)
            if action == "cancel":
                assert c.post(API + "/jobs/" + ids["job"] + "/cancel").is_success
                assert a.run(ids["job"]) == "cancelled"
            else:
                worker = a
                if action == "expire":
                    worker = Consumer(stack, t, rows, when=DUE + timedelta(days=95))
                elif action == "change":
                    created(c, rule, uid=current["uid"], version=current["version"])
                else:
                    assert c.post(
                        ROOT,
                        json=dict(action="pause", uid=current["uid"], version=current["version"]),
                    ).is_success
                assert worker.run(ids["job"]) == "failed", action
                assert job(c, ids["job"])["error"] == "review_required"
            assert not read(ids)["items"]
        print("Pause, cancel, revision and expiry blocked", flush=True)
        weekly = c.get(ROOT).json()["templates"]["Weekly analytics"]["rule"]
        _, daily = manual(c, weekly)
        assert b.run(daily["job"]) == "done"
        assert record(c, daily["run"])["review"]["days"] == 7
        crashed = Consumer(stack, t, rows, "two")
        _, lost = copy_run(m, crashed)
        original = read(lost)
        assert len(original["items"]) == 2
        crashed.stop()
        assert a.run(lost["job"]) == "working"
        print("Killed after two committed items", flush=True)
        export(other["c"], foreign, other["app"].state.assistant.root)
        from app.repositories.planning import state

        with (
            occurrences.member(other["app"], other["access"]),
            other["app"].state.sessions.begin() as s,
        ):
            row = state(s)
            local = {**row.data.get("workbench", {}), "notices": [dict(kind="new", id="notice")]}
            row.data = {**row.data, "workbench": local}
            row.version += 1
        second = other["c"]
        snapshot = second.get(API + "/jobs").json()["snapshot"]
        note = second.post(API + "/jobs/notifications", json={"snapshot": snapshot}).json()["id"]
        assert foreign.run(note, "notifications") == "done"
        assert foreign.run(note, "notifications") == "done"
        assert job(second, note)["summary"] == {"new": 1} and job(second, note)["attempts"] == 1
        print("R9 private notice digest delivered once", flush=True)
        due = datetime.fromisoformat(job(c, lost["job"])["retryAt"])
        wait = (due - datetime.now(UTC)).total_seconds()
        if wait > 0:
            time.sleep(wait + 0.05)
        recovered = Consumer(stack, t, rows)
        assert recovered.run(lost["job"]) == "resume_required"
        assert c.post(API + "/jobs/" + lost["job"] + "/resume").is_success
        assert recovered.run(lost["job"]) == "done"
        resumed = read(lost)
        assert (
            original["selection"] == resumed["selection"]
            and original["inputs"] == resumed["inputs"]
        )
        assert set(original["items"]) <= set(resumed["items"])
        assert job(c, lost["job"])["attempts"] == 2
        outcomes(m, rows, lost["run"])
        print("Expired lease, explicit recovery attempt 2, no reselection", flush=True)
        for item in (m, other):
            doc = item["doc"]
            assert (
                sha256(
                    item["c"].get("/api/product/assistant/download/" + doc + "/original").content
                ).hexdigest()
                == doc
            )
            print("Unchanged approved CV v2", doc, flush=True)
        revoked = Consumer(stack, t, rows, "third")
        _, cut = copy_run(m, revoked)
        with Session(t[0]) as s:
            from app.repositories.planning import PlanningState

            assert len(s.get(PlanningState, occurrences.slot(cut["run"])).data["items"]) == 2
        grant(t, "learner0", "removed")
        assert revoked.release() != "done"
        assert a.run(cut["job"]) == "denied"
        grant(t, "learner0")
        assert Consumer(stack, t, rows).run(cut["job"]) == "denied"
        with Session(t[0]) as s:
            assert len(s.get(PlanningState, occurrences.slot(cut["run"])).data["items"]) == 2
        print(
            "Revocation before third commit, restart and re-grant retained exactly two", flush=True
        )
    assert not net
    print("Independent worker proof passed. External attempts 0")


if __name__ == "__main__":
    private = initialize()
    flags()
    os.environ["CAREERPILOT_LOCAL_JOBS"] = "process"
    proof(private)
