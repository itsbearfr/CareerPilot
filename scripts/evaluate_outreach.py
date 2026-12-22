"""Offline evaluator. Uses only the same disposable host as the student journey."""

from base64 import urlsafe_b64decode
from contextlib import ExitStack
from email import policy
from email.parser import BytesParser
from uuid import uuid4

from outreach_smoke import (
    NOW,
    PATH,
    candidate,
    client,
    employer,
    fixture_sessions,
    host_for,
    initialize,
    isolated,
    jobs,
    post,
    read,
)

SIM = PATH + "/simulation"


def evidence(app):
    from app.models import Application, CommunicationOutbox, QueueOutbox
    from app.outreach import execution_ledger as ledger
    from app.outreach.execution_domain import IST
    from app.outreach.execution_models import Audit, Operation
    from app.repositories.planning import PlanningState
    from sqlalchemy import func, select

    with fixture_sessions(app)() as s:
        rows = s.scalars(select(Operation)).all()
        calls = [
            r.data for r in s.scalars(select(PlanningState).where(PlanningState.id.like("fake-%")))
        ]
        events = [a.data["kind"] for a in s.scalars(select(Audit))]

        def count(model):
            return s.scalar(select(func.count()).select_from(model))

        demo = app.state.outreach_rehearsal
        stats = dict(
            attempts=len(calls),
            operations=len(rows),
            reservations=events.count("reserved"),
            held=sum(r.status != "accepted" for r in rows),
            charges=ledger.usage(
                s, demo.sender, NOW.astimezone(IST).date().isoformat(), prospective=True
            ),
            receipts=sum(r.status == "accepted" and bool(r.data["receipt"]) for r in rows),
            verified=sum(
                events.count(k)
                for k in ("gmail_acceptance_verified", "manual_acceptance_reconciled")
            ),
            deliveries=sum(r.data["delivery"] == "delivered" for r in rows),
            followups=sum(
                any(r.id == c["operation"] and r.data["package"].get("reply") for r in rows)
                for c in calls
            ),
            applications=count(Application),
            outbox=count(QueueOutbox) + count(CommunicationOutbox),
        )
        assert stats["applications"] == stats["outbox"] == stats["deliveries"] == 0
        assert (
            stats["operations"] == stats["reservations"] and stats["receipts"] == stats["verified"]
        )
        assert len({v["operation"] for v in calls}) == len(calls)
        return stats


def check(app, n, attempts=None, held=0, children=0):
    return verify_stats(evidence(app), n, attempts, held, children)


def verify_stats(v, n, attempts, held, children):
    assert v["deliveries"] == 0
    assert v["charges"] == n and v["attempts"] == (n if attempts is None else attempts), v
    assert (
        v["operations"] == n + children
        and v["held"] == held
        and v["receipts"] == n + children - held
    ), v
    assert v["followups"] == children, v
    return v


def exact(raw, item, pdf):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    assert [str(msg[k]).strip() for k in ("From", "To", "Subject")] == [
        item[k] for k in ("sender", "recipient", "subject")
    ]
    assert not msg.get_all("Cc") and not msg.get_all("Bcc")
    assert msg.get_body().get_content().replace("\r\n", "\n") == item["body"] + "\n"
    assert [p.get_payload(decode=True) for p in msg.iter_attachments()] == ([pdf] if pdf else [])


def payload(c, item, action):
    return dict(
        action=action,
        version=read(c, "/outreach")["version"],
        key=item["key"],
        revision=item["revision"],
        binding=item["binding"],
        operation=str(uuid4()),
    )


def decision(c, item, action):
    response = c.post(SIM, json=payload(c, item, action))
    assert response.is_success, (action, response.status_code, response.json().get("detail"))
    return response.json()


def create(c, app, job, doc=None):
    from app.opportunities.identity import legacy_key

    with fixture_sessions(app).begin() as s:
        employer(s, job, job["external_id"])
    args = dict(key=legacy_key(job), document=doc)
    draft = post(c, **args)
    assert not draft["holds"], draft["holds"]
    return post(c, **args, action="save", binding=draft["binding"], operation=str(uuid4()))


def boot(stack, target, rows, net):
    host, tokens, apps = host_for(stack, [target], rows, net)
    c = stack.enter_context(client(host, tokens[0]))
    return c, apps[0], host, tokens[0]


def tests(private, net):
    from app.workbench.samples import listing

    rows = jobs() + [
        listing("lab" + str(i), route="email", accepts_enquiries=True) for i in range(25)
    ]
    extra = iter(rows[-25:])
    with isolated(private, net) as target, ExitStack() as stack:
        c, app, host, token = boot(stack, target, rows, net)
        doc = candidate(c, app)[1]["document_id"]
        demo = app.state.outreach_rehearsal
        demo.limit = 3
        draft = create(c, app, rows[0], doc)
        assert c.post(SIM, json=payload(c, draft, "simulate")).status_code == 409
        approved = decision(c, draft, "approve")
        print("approved", check(app, 0), flush=True)
        click = payload(c, approved, "simulate")
        response = c.post(SIM, json=click)
        assert response.is_success, response.status_code
        result = response.json()
        assert result["status"] == "accepted", result.get("holds")
        assert c.post(SIM, json=click).json()["status"] == "accepted"
        assert c.post(SIM, json={**click, "action": "recover"}).status_code == 409
        observed = demo.transport.observed(result["operationId"])
        raw = urlsafe_b64decode(observed["resource"]["raw"])
        data = app.state.assistant.download(doc, "original").read_bytes()
        exact(raw, draft, data)
        print("approved message and replay", check(app, 1), flush=True)

        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier, Event
        from types import SimpleNamespace
        from unittest.mock import patch

        from app.applications.domain import digest
        from app.campaigns import chat_outreach
        from app.outreach import execution_ledger as ledger
        from app.outreach.execution_models import Operation

        with fixture_sessions(app)() as s:
            op = s.get(Operation, result["operationId"])
            selection = dict(operation_id=op.id, package=op.data["package"])

        def dispatch_existing(_):
            return ledger.dispatch(fixture_sessions(app), op.id, demo.transport, clock=lambda: NOW)

        typed = SimpleNamespace(
            sessions=fixture_sessions(app),
            config=dict(workspace_outreach_commands_enabled=True, monitoring_enabled=True),
            monitor=lambda: dict(status="complete", coverage_gaps=0),
            send_candidate=dispatch_existing,
        )
        request = chat_outreach.Request(
            operation_id="synthetic-typed-replay", selection_hash=digest(selection)
        )
        with patch.object(
            chat_outreach,
            "plan",
            return_value=dict(selection_hash=digest(selection), _items=[selection]),
        ):
            assert chat_outreach.execute(typed, request)["status"] == "completed"
        assert dispatch_existing("hourly")["status"] == "accepted"
        assert len(demo.transport.calls) == 1
        check(app, 1)

        def wrong(call):
            try:
                call()
            except AssertionError:
                return
            raise AssertionError("negative_control_not_detected")

        wrong(lambda: exact(raw, {**draft, "recipient": "other@monthly.invalid"}, data))
        wrong(lambda: exact(raw, draft, data + b"x"))
        wrong(lambda: verify_stats({**evidence(app), "charges": 2}, 1, 1, 0, 0))
        wrong(lambda: verify_stats({**evidence(app), "deliveries": 1}, 1, 1, 0, 0))
        second = decision(c, create(c, app, next(extra)), "approve")
        click = payload(c, second, "simulate")
        barrier = Barrier(2)

        def press(body):
            with client(host, token) as tab:
                barrier.wait(timeout=10)
                return tab.post(SIM, json=body).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(press, [click, click])) == [200, 200]
        print("two independent including concurrent click", check(app, 2), flush=True)
        last = [decision(c, create(c, app, next(extra)), "approve") for _ in range(2)]
        clicks = [payload(c, v, "simulate") for v in last]
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(press, clicks))
            assert sorted(codes) == [200, 409]
        assert c.post(SIM, json=payload(c, last[codes.index(409)], "simulate")).status_code == 409
        print("final slot", check(app, 3), flush=True)

    with isolated(private, net) as target, ExitStack() as stack:
        c, app, host, token = boot(stack, target, rows, net)
        doc = candidate(c, app)[1]["document_id"]
        demo = app.state.outreach_rehearsal
        for field, value in [
            ("recipient", "edited@changed.invalid"),
            ("subject", "Custom"),
            ("body", "Redis experience"),
        ]:
            item = decision(c, create(c, app, next(extra)), "approve")
            args = dict(key=item["key"], revision=1, **{field: value})
            fresh = post(c, **args)
            assert field in fresh["changedFields"]
            edited = post(
                c, **args, action="save", binding=fresh["binding"], operation=str(uuid4())
            )
            assert "approvedUntil" not in edited
            assert c.post(SIM, json=payload(c, item, "simulate")).status_code == 409
        item = decision(c, create(c, app, next(extra), doc), "approve")
        path = app.state.assistant.download(doc, "original")
        old = path.read_bytes()
        path.write_bytes(old + b"altered")
        assert c.post(SIM, json=payload(c, item, "simulate")).status_code == 409
        path.write_bytes(old)
        sender = demo.sender
        demo.sender = "another@study.invalid"
        assert c.post(SIM, json=payload(c, item, "simulate")).status_code == 409
        demo.sender = sender
        print("bound changes", check(app, 0), flush=True)
        waiting, release = Event(), Event()

        def blocked():
            waiting.set()
            assert release.wait(25)

        demo.transport.before = blocked
        click = payload(c, item, "simulate")
        with ThreadPoolExecutor(max_workers=1) as pool, client(host, token) as worker:
            future = pool.submit(worker.post, SIM, json=click)
            assert waiting.wait(15)
            try:
                check(app, 1, 0, 1)
                demo.transport.before = None
                assert c.post(SIM, json=click).json()["status"] == "reserved"
                assert decision(c, item, "recover")["status"] == "accepted"
            finally:
                release.set()
            assert future.result().status_code == 409
        print("preflight recovery", check(app, 1), flush=True)
        item = decision(c, create(c, app, next(extra)), "approve")
        demo.transport.lose_ack = True
        click = payload(c, item, "simulate")
        uncertain = c.post(SIM, json=click).json()
        assert uncertain["status"] == "uncertain" and not uncertain["receipt"]
        print("lost acknowledgement", check(app, 2, 2, 1), flush=True)
        stack.close()
        c, app, host, token = boot(stack, target, rows, net)
        assert c.post(SIM, json=click).json()["status"] == "uncertain"
        check(app, 2, 2, 1)
        action = payload(c, item, "reconcile")
        for _ in range(2):
            assert c.post(SIM, json=action).json()["status"] == "accepted"
        demo = app.state.outreach_rehearsal
        assert not demo.transport.calls
        print("reconciled twice", check(app, 2), flush=True)
        from datetime import timedelta

        from app.campaigns.store import revoke
        from app.models import RecruiterContact

        def gate(reason, item):
            def interrupt():
                with fixture_sessions(app).begin() as s:
                    if reason == "optout":
                        ledger.opt_out(s, sender, item["recipient"], NOW)
                    if reason == "campaign":
                        revoke(s, "sandbox-" + item["operationId"], 1, now=NOW)
                    if reason == "expiry":
                        demo.now = NOW + timedelta(minutes=11)
                    if reason == "stale":
                        contact = s.get(RecruiterContact, item["proof"]["id"])
                        contact.details = {**contact.details, "clearance": {}}
                    if reason == "reply":
                        from app.models import IncomingCommunication

                        s.add(
                            IncomingCommunication(
                                id=str(uuid4()),
                                account=sender,
                                message_id="response",
                                thread_id="prior",
                                classification=dict(category="rejection"),
                                original=dict(sender=item["recipient"]),
                                received_at=NOW,
                            )
                        )
                    if reason == "stop":
                        ledger.set_stop(s, sender, now=NOW)

            return interrupt

        item = decision(c, create(c, app, next(extra)), "approve")
        demo.transport.after = gate("optout", item)
        assert decision(c, item, "simulate")["status"] == "accepted"
        demo.transport.after = None
        print("late opt-out", check(app, 3), flush=True)
        item = decision(c, create(c, app, next(extra)), "approve")
        demo.transport.before = lambda: host.accounts.memberships.remove(target[1])
        denied = c.post(SIM, json=payload(c, item, "simulate"))
        assert denied.status_code == 401
        host.accounts.memberships.add(target[1])
        print("membership revoked", check(app, 4, 3, 1), flush=True)
        for i, reason in enumerate(("campaign", "expiry", "stale", "reply", "optout", "stop"), 1):
            item = decision(c, create(c, app, next(extra)), "approve")
            demo.transport.before = gate(reason, item)
            held = decision(c, item, "simulate")
            assert held["status"] == "reserved" and held["holds"]
            demo.now = NOW
            print(reason, check(app, 4 + i, 3, i + 1), flush=True)


def main():
    private = initialize()
    net = []
    tests(private, net)
    from outreach_cases import run

    run(private, net)
    assert not net
    print("External attempts", len(net))


if __name__ == "__main__":
    main()
