"""Offline R10 observations and rejection controls, with an independent result key."""

import os
from contextlib import ExitStack
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from unittest.mock import patch

from benchmark_ingestion import initialize
from board_smoke import API, client
from outreach_smoke import employer, isolated, pdf
from studio_smoke import host_for
from verify_builder import MAIN, NOW
from verify_occurrences import DUE, ROOT, bind, created, done, event, history, listener, qualify

EXPECTED = ["silver", "hazel", "cedar", "quartz", "pine"]
BEYOND = ["linen", "coral"]


def fixture():
    from app.workbench.samples import listing

    def job(label, gaps, **kw):
        missing = "Java Rust AWS Clojure Go Redis".split()[:gaps]
        return listing(
            label,
            route="email",
            accepts_enquiries=True,
            observed_at=NOW.isoformat(),
            posted_at="2027-01-07",
            required_skills=["Python", "SQL", *missing],
            **kw,
        )

    def pay(n):
        return dict(currency="INR", period="month", amount=n)

    anchor = job("silver", 0, compensation=pay(25000))
    return [
        job("coral", 6),
        job("alias", 0, deadline="2027-01-10"),
        job("cedar", 2),
        job("unpriced", 1, compensation=None),
        job("pine", 4),
        anchor,
        job("abroad", 0, countries=["US"]),
        job("linen", 5),
        job("quartz", 3),
        job("low", 1, compensation=pay(24999)),
        job("hazel", 1),
        dict(anchor),
    ]


def protect(c, app, grant, label):
    from app.workbench.occurrences import member
    from app.workbench.samples import seed

    v = seed(c)
    for n in (1, 2):
        raw = pdf(f"Synthetic {label} revision {n}")
        res = c.post(
            "/api/v2/resumes",
            params={"expected_version": v["version"]},
            content=raw,
            headers={"X-Document-Name": "student.pdf", "Content-Type": "application/octet-stream"},
        )
        res.raise_for_status()
        v = res.json()
    doc = v["resumes"][1]
    assert doc["version"] == 2 and doc["document_id"] == sha256(raw).hexdigest()
    with member(app, grant):
        app.state.assistant.approve_base(doc["document_id"], doc["document_id"], True)
    return doc["document_id"]


def company(label):
    from app.campaigns.prospects import normalized_company

    return normalized_company("Example " + label)


def past(days):
    return dict(
        kind="verified_sent", company="previousname", at=(DUE - timedelta(days=days)).isoformat()
    )


def seed_history(target, rows):
    from app.repositories.planning import PlanningState
    from sqlalchemy.orm import Session

    ledger = dict(companies={}, aliases={"previousname": company("alias")})
    with Session(target[0]) as s, s.begin():
        for job in rows:
            label = job["external_id"]
            if company(label) in ledger["companies"]:
                continue
            employer(s, job, label, NOW)
            ledger["companies"][company(label)] = {
                "complete": True,
                "from": (DUE - timedelta(days=31)).isoformat(),
                "until": DUE.isoformat(),
                "events": [past(10)] if label == "alias" else [],
            }
        s.add(PlanningState(id="automation-history", version=1, data=ledger))
    return ledger


def install(stack, targets, rows, net, *, fresh=True):
    host, tokens, apps = host_for(stack, targets, rows, net)
    members = []
    for i, target in enumerate(targets):
        app = apps[i]
        app.state.catalog = deepcopy(rows)
        lab, grant = bind(target, app, tokens[i])
        c = stack.enter_context(client(host, tokens[i]))
        info = dict(app=app, lab=lab, grant=grant, c=c, token=tokens[i], target=target)
        if fresh:
            info.update(doc=protect(c, app, grant, str(i)), ledger=seed_history(target, rows))
        members.append(info)
    return host, members


def download(doc):
    return "/api/product/assistant/download/" + doc + "/original"


def integrity(m):
    from app.models import Application, CommunicationOutbox, Outreach, QueueOutbox
    from app.outreach.execution_models import Audit, Control, Operation
    from app.repositories.planning import PlanningState
    from app.workbench.planner import fingerprint
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    doc = m["doc"]
    c = m["c"]
    blob = c.get(download(doc))
    assert blob.is_success and sha256(blob.content).hexdigest() == doc
    with Session(m["target"][0]) as s:
        data = s.get(PlanningState, "operator").data
        assistant = data["assistant"]
        assert (
            assistant["base_id"] == doc
            and assistant["documents"][doc]["status"] == "approved_local_base"
        )
        assert not m["lab"].transport.calls
        assert not any(
            s.scalar(select(func.count()).select_from(k))
            for k in (
                Operation,
                Audit,
                Application,
                CommunicationOutbox,
                QueueOutbox,
                Outreach,
                Control,
            )
        )
        assert not data.get("workbench", {}).get("drafts")
        return fingerprint(
            [
                assistant["documents"][doc],
                assistant["base_id"],
                data.get("packages"),
                data.get("planning_stopped"),
                data.get("workbench", {}).get("rules"),
            ]
        )


def plan(c, choice="Unsent enquiry drafts for review"):
    proposal = c.post(ROOT, json=dict(action="compile", prompt=MAIN)).json()
    assert proposal["rule"]["pending"] == ["draft"]
    return c.post(ROOT, json=dict(action="compile", prompt=choice, rule=proposal["rule"])).json()[
        "rule"
    ]


def reviews(c, rid):
    r = c.get(ROOT + "/runs/" + rid + "/reviews")
    r.raise_for_status()
    return r.json()["items"]


def record(c, key):
    return next(v for v in history(c) if v["id"] == key)


def labels(rows):
    from app.opportunities.identity import legacy_key

    return {legacy_key(j): j["external_id"] for j in rows}


def observe(c, rid, rows, paused):
    run = record(c, rid)
    info = run["info"]
    drafts = reviews(c, rid)
    ids = labels(rows)
    assert run["status"] == "done" and run["steps"] == {"find": "done", "draft": "done"}
    assert all(
        d["simulation"]
        and d["kind"] == "enquiry"
        and d["status"] == "review"
        and d["schema"] == "outreach.v1"
        and d["permission"] == "none"
        and not d["attachment"]
        and d["body"]
        and d["recipient"].endswith(".invalid")
        for d in drafts
    )
    assert run["outputs"] == [d["key"] for d in drafts]
    return dict(
        rows=info["rows"],
        duplicates=info["duplicates"],
        counts=info["counts"],
        groups={k: [ids[i["key"]] for i in entries] for k, entries in info["samples"].items()},
        reasons={
            ids[i["key"]]: i["reason"] for k in ("review", "excluded") for i in info["samples"][k]
        },
        drafts=[ids[d["roleKey"]] for d in drafts],
        paused=paused,
    )


def judge(o):
    assert o["rows"] == 12 and o["duplicates"] == 1
    assert o["counts"] == dict(selected=5, held=0, beyond=2, review=1, excluded=3)
    g = o["groups"]
    assert o["drafts"] == g["selected"] == EXPECTED and g["beyond"] == BEYOND
    assert not o["paused"] and len(set(o["drafts"])) == 5
    assert sorted(g["excluded"]) == ["abroad", "alias", "low"] and g["review"] == ["unpriced"]
    assert o["reasons"] == {
        "alias": "Recently contacted (company or verified alias)",
        "abroad": "Country permission conflict",
        "low": "Pay below_minimum",
        "unpriced": "Pay unknown",
    }


def controls(observed):
    judge(observed)
    for mutation in (
        dict(drafts=EXPECTED + [EXPECTED[0]]),
        dict(drafts=EXPECTED[:4] + ["alias"]),
        dict(paused=True),
    ):
        try:
            judge({**observed, **mutation})
        except AssertionError:
            continue
        raise AssertionError("negative control accepted")


def primary(m, rows):
    app, grant, c, lab = (m[k] for k in ("app", "grant", "c", "lab"))
    before = integrity(m)
    proposal = plan(c)
    saved = created(c, proposal)
    payload = event(saved)
    with listener(app, grant) as post:
        post(payload, 409)
        qualify(app, grant, saved)
        lab.now = DUE
        from app.workbench import projection

        with patch.object(projection, "rank", wraps=projection.rank) as rank:
            result = post(payload)
            done(c, result["job"])
            replay = post(payload)
            assert replay["replay"] and replay["run"] == result["run"] and rank.call_count == 1
        assert len(history(c)) == len(c.get(API + "/jobs").json()["jobs"]) == 1
        pause = c.post(ROOT, json=dict(action="pause", uid=saved["uid"], version=2))
        assert pause.json()["status"] == "paused"
        post(payload, 409)
        observed = observe(c, result["run"], rows, len(history(c)) != 1)
        print("Observed", observed, flush=True)
        controls(observed)
        assert not c.get(API + "/outreach").json()["items"]
        assert before == integrity(m)
        print(
            "Approved local CV v2 before and after", m["doc"], "unchanged. One rank; controls 3/3."
        )
    return result["run"]


def variants(m, rows):
    from app.models import RecruiterContact
    from app.repositories.planning import PlanningState
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    app, c, lab = m["app"], m["c"], m["lab"]
    lab.now = DUE
    p = plan(c)
    initial = integrity(m)

    def replace(value):
        with Session(m["target"][0]) as s, s.begin():
            entry = s.get(PlanningState, "automation-history")
            entry.data = value
            entry.version += 1

    def manual(rule):
        saved = created(c, rule)
        res = c.post(ROOT + "/simulate", json=event(saved))
        res.raise_for_status()
        key = res.json()["run"]
        done(c, res.json()["job"])
        return record(c, key)

    def preview():
        out = c.post(ROOT, json=dict(action="preview", rule=p))
        out.raise_for_status()
        return out.json()

    def held(label, why):
        result = preview()
        assert any(
            r["company"] == "Example " + label and why in r["reason"]
            for r in result["samples"]["held"]
        )
        assert result["counts"]["selected"] == 5

    replace({})
    blocked = manual(p)
    assert blocked["status"] == "held" and blocked["info"]["counts"]["held"] == 8
    assert not reviews(c, blocked["id"])
    ledger = deepcopy(m["ledger"])
    ledger["companies"][company("silver")]["complete"] = False
    replace(ledger)
    held("silver", "partial")
    partial = manual(p)
    assert partial["status"] == "partial" and len(partial["outputs"]) == 5
    replace(m["ledger"])
    for j in app.state.catalog:
        if j["external_id"] == "silver":
            j["route"] = "portal_only"
    held("silver", "enquiry route")
    app.state.catalog = deepcopy(rows)
    with Session(m["target"][0]) as s, s.begin():
        contact = s.scalar(
            select(RecruiterContact).where(RecruiterContact.email == "jobs@hazel.invalid")
        )
        details = deepcopy(contact.details)
        old = deepcopy(details)
        old["professional_verification"]["observed_at"] = (DUE - timedelta(days=2)).isoformat()
        contact.details = old
        cid = contact.id
    held("hazel", "stale")
    with Session(m["target"][0]) as s, s.begin():
        s.get(RecruiterContact, cid).details = details
    for label in ("uncertain", "duplicate", "suppressed", "opt_out"):
        ledger = deepcopy(m["ledger"])
        ledger["companies"][company("silver")][label] = True
        replace(ledger)
        held("silver", label.replace("_", " "))
    for seconds in (-1, 0, 1):
        ledger = deepcopy(m["ledger"])
        entry = ledger["companies"][company("alias")]
        entry["events"][0]["at"] = (
            DUE - timedelta(days=30) + timedelta(seconds=seconds)
        ).isoformat()
        replace(ledger)
        result = preview()
        assert result["counts"]["excluded"] == (3 if seconds >= 0 else 2)
        if seconds < 0:
            assert result["samples"]["selected"][0]["company"] == "Example alias"
    replace(m["ledger"])
    app.state.catalog = []
    empty = manual(p)
    assert empty["status"] == "empty" and not empty["outputs"]
    app.state.catalog = deepcopy(rows)
    cv = manual(plan(c, "CV drafts"))
    items = reviews(c, cv["id"])
    assert len(items) == 5 and all(
        r["kind"] == "cv" and r["blocks"] and not r["attachment"] for r in items
    )
    assert initial == integrity(m)
    print(
        "Unknown 0, partial 5, portal, stale, uncertain, suppressed, opt-out, duplicate, "
        "cutoff -1/0/+1, empty and five independent CV drafts passed."
    )


def interrupt(m, post, *, revoke=False):
    import threading

    from app.workbench import automation_work
    from app.workbench import job_queue as queue
    from app.workbench import occurrences as occ
    from app.workbench.common import clock

    c, app, grant = m["c"], m["app"], m["grant"]
    saved = created(c, plan(c))
    qualify(app, grant, saved)
    m["lab"].now = DUE
    stopped = threading.Event()

    class LostProcess(BaseException):
        pass

    original = automation_work.advance
    old_fence = automation_work.fence

    def interrupted(*args):
        result = original(*args)
        if not revoke and len(reviews(c, args[-1])) == 2:
            stopped.set()
            raise LostProcess()
        return result

    def gate(*args):
        if revoke and len(args[2]["items"]) == 3:
            grant.accounts.memberships.remove(grant.user)
            stopped.set()
        old_fence(*args)

    with (
        patch.object(automation_work, "advance", interrupted),
        patch.object(automation_work, "fence", gate),
    ):
        r = post(event(saved))
        assert stopped.wait(15)
    if revoke:
        assert c.get(ROOT).status_code == 401
        post(event(saved), 403)
        grant.accounts.memberships.add(grant.user)
    with occ.member(app, grant):
        with app.state.sessions.begin() as s, queue.locked(s, app) as book:
            job = queue.get(book, r["job"])
            assert job["status"] == "working"
            job["due"] = (clock() - timedelta(seconds=1)).isoformat()
    assert len(reviews(c, r["run"])) == 2
    return saved, r


def recover(stack, targets, rows, net, members):
    from app.workbench import automation_work, projection
    from app.workbench import occurrences as occ
    from fastapi import HTTPException

    a, b = members
    with listener(a["app"], a["grant"]) as post:
        saved, r = interrupt(a, post)
    before = reviews(a["c"], r["run"])
    host, restarted = install(stack, targets, list(reversed(rows)), net, fresh=False)
    fresh = restarted[0]
    fresh["lab"].now = DUE
    c = fresh["c"]
    job = API + "/jobs/" + r["job"]
    with listener(fresh["app"], fresh["grant"]) as post:
        assert post(event(saved))["run"] == r["run"]
        with patch.object(projection, "rank", side_effect=AssertionError("reranked")):
            assert c.post(job + "/local").json()["status"] == "done"
    assert c.get(job).json()["attempts"] == 2
    final = reviews(c, r["run"])
    assert final[:2] == before and len({item["key"] for item in final}) == 5
    assert [labels(rows)[item["roleKey"]] for item in final] == EXPECTED
    with occ.member(fresh["app"], fresh["grant"]):
        try:
            automation_work.advance(fresh["app"], r["job"], 1, r["run"])
        except HTTPException:
            pass
        else:
            raise AssertionError("stale write")
    assert final == reviews(c, r["run"])
    print("Restart and reorder, 2 to 5, attempt 2, stable selection. Stale write rejected.")
    with listener(b["app"], b["grant"]) as post:
        for mode in ("pause", "revocation", "cancel", "withdraw"):
            saved, r = interrupt(b, post, revoke=mode == "revocation")
            job = API + "/jobs/" + r["job"]
            other = b["c"]
            if mode == "pause":
                other.post(
                    ROOT, json=dict(action="pause", uid=saved["uid"], version=2)
                ).raise_for_status()
                assert other.post(job + "/local").json()["status"] == "failed"
            elif mode == "revocation":
                grant = b["grant"]
                grant.accounts.memberships.remove(grant.user)
                try:
                    assert other.post(job + "/local").status_code == 401
                finally:
                    grant.accounts.memberships.add(grant.user)
                other.post(job + "/cancel").raise_for_status()
            elif mode == "cancel":
                assert other.post(job + "/cancel").json()["status"] == "cancelled"
            else:
                b["app"].state.catalog = [j for j in rows if j["external_id"] != "cedar"]
                assert other.post(job + "/local").json()["status"] == "done"
                partial = record(other, r["run"])
                assert partial["status"] == "partial" and len(partial["outputs"]) == 4
                assert partial["holds"][0]["reason"] == "Listing changed or withdrawn"
                b["app"].state.catalog = deepcopy(rows)
                continue
            assert len(reviews(other, r["run"])) == 2
    print("Pause, revocation before persistence and cancellation stayed at two. Withdrawal held.")


def main():
    private = initialize()
    os.environ["CAREERPILOT_AUTOMATIONS"] = "1"
    os.environ["CAREERPILOT_LOCAL_JOBS"] = "local"
    net = []
    with ExitStack() as stack:
        targets = [
            stack.enter_context(isolated(private, net, 45472 + i, "auto" + str(i)))
            for i in range(2)
        ]
        rows = fixture()
        host, members = install(stack, targets, rows, net)
        a, b = members
        rid = primary(a, rows)
        assert not history(b["c"])
        assert b["c"].get(ROOT + "/runs/" + rid + "/reviews").status_code == 409
        denied = b["c"].get(download(a["doc"]))
        assert denied.status_code == 409 and denied.json() == {"detail": "document_not_found"}
        assert b["doc"] != a["doc"]
        original = [integrity(x) for x in members]
        variants(b, rows)
        recover(stack, targets, rows, net, members)
        assert [integrity(x) for x in members] == original
    assert not net
    print("External attempts", len(net))


if __name__ == "__main__":
    main()
