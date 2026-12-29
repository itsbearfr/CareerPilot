"""Verified disposable fixtures for cursor recovery and the two real ledger child slots."""

import base64
import json
import statistics
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
from time import perf_counter
from unittest.mock import patch

from app.applications.domain import ApplicationError, digest
from app.campaigns import followups
from app.campaigns.outreach import permission
from app.models import CommunicationNotification, IncomingCommunication
from app.outreach import execution_ledger as ledger
from app.outreach.domain import CommunicationError
from app.outreach.execution_domain import IST, MessagePackage
from app.outreach.execution_models import Operation
from app.workbench.mail_review import consume, fixture_message, reference
from app.workbench.samples import listing
from benchmark_ingestion import Counters
from evaluate_outreach import boot, create, decision, evidence
from outreach_smoke import NOW, candidate, fixture_sessions, isolated, post, read
from sqlalchemy import event, select


def observed(sessions, op):
    with sessions() as s:
        return s.get(Operation, op)


def counts(sessions, op):
    with sessions() as s:
        messages = s.scalars(select(IncomingCommunication)).all()
        mids = {m.message_id for m in messages if m.classification["operation_id"] == op}
        notices = s.scalars(select(CommunicationNotification)).all()
        return len(mids), sum(n.payload["message_id"] in mids for n in notices)


def hint(history, target):
    data = json.dumps(dict(emailAddress=history.account, historyId=str(target))).encode()
    return dict(
        subscription=history.subscription, message=dict(data=base64.b64encode(data).decode())
    )


def assert_stopped(t):
    assert len(t["events"]) == 1 and t["decision"] == "Follow-up stopped"


def interruptions(sessions, demo, item):
    from app.workbench.mail_review import notification

    history = demo.history
    op = item["operationId"]
    key = item["key"]
    parent = observed(sessions, op)

    def poll(target=None):
        return consume(sessions, demo, key, trigger=hint(history, target) if target else None)

    history.readable = False
    assert poll()["coverage"] == "unavailable"
    history.readable = True
    assert poll()["coverage"] == "confirmed zero"
    history.subscription = "synthetic-private"
    assert notification(hint(history, 7), history.subscription, demo.sender) == 7
    assert poll(7)["coverage"] == "partial" and counts(sessions, op) == (0, 0)
    history.renewal_failure = True
    history.expired = True
    assert poll()["coverage"] == "partial"
    history.expired = False
    # Nonconsecutive provider IDs. A page starting at 5 cannot cover cursor zero.
    history.pages[op] = [(5, 7, [], False)]
    assert poll(5)["coverage"] == "partial"
    event = fixture_message(parent, "Interested in your project. Please do not contact us.")
    history.pages[op] = [(0, 5, [event], True)]

    def interrupt():
        raise InterruptedError()

    history.after_commit = interrupt
    try:
        poll(7)
    except InterruptedError:
        pass
    else:
        raise AssertionError("interruption not exercised")
    m = observed(sessions, op).data["monitoring"]
    assert not m["coverage_complete"] and m["cursor"] == 5 and m["followup_stop"]
    assert (op, 5) not in history.acknowledged and counts(sessions, op) == (1, 1)
    history.after_commit = None
    history.pages[op].append((5, 7, [event], False))
    with ThreadPoolExecutor(max_workers=3) as pool:
        checks = list(pool.map(poll, [7, None, 5]))
    for t in checks:
        assert_stopped(t)
        assert t["coverage"] == "current" and "failed" in t["watch"]
    assert_stopped(poll())
    try:
        assert_stopped({**checks[0], "decision": "Proposal only"})
    except AssertionError:
        pass
    else:
        raise AssertionError("missed suppression not detected")
    assert counts(sessions, op) == (1, 1)
    with sessions() as s:
        assert digest(item["recipient"]) in ledger.control(s, demo.sender).data["optouts"]
    # Polling stays conservative until a complete replacement cursor is supplied.
    history.renewal_failure = False
    history.expired = True
    history.snapshots[op] = dict(cursor=11, events=[event], complete=False)
    assert poll(11)["coverage"] == "partial"
    assert observed(sessions, op).data["monitoring"]["cursor"] == 7
    history.snapshots[op]["complete"] = True
    recovered = poll(11)
    assert recovered["watch"] == "active" and recovered["coverage"] == "current"
    assert observed(sessions, op).data["monitoring"]["cursor"] == 11
    assert_stopped(recovered)
    assert counts(sessions, op) == (1, 1)
    history.expired = False
    history.pages[op] = [(11, 11, [], False)]
    prior = demo.now
    try:
        demo.now = datetime.fromisoformat(recovered["watchExpiry"]) - timedelta(minutes=30)
        renewed = poll()
        assert renewed["watchExpiry"] > recovered["watchExpiry"]
        assert_stopped(renewed)
        assert counts(sessions, op) == (1, 1)
    finally:
        demo.now = prior
    history.subscription = None
    history.renewal_failure = False
    print(
        "History gap, expired cursor, interrupted ack and three consumers",
        counts(sessions, op),
        flush=True,
    )


def reset_fixture_window(sessions, demo):
    # The prospective window is at most a week. Install a distinct synthetic period.
    # This never extends a message approval or rewrites the original campaign manifest.
    now = demo.now
    with sessions.begin() as s:
        demo.verify(s, demo.owner)
        ledger.set_stop(s, demo.sender, now=now)
        mark = digest(["synthetic-period", now.isoformat()])
        ledger.install_prospective_policy(
            s,
            demo.sender,
            dict(
                scope="careerpilot_prospective_only",
                actor="user",
                legacy_external_unknown=True,
                limit=10,
                approval_sha256=mark,
                starts_at=now.isoformat(),
                expires_at=(now + timedelta(days=7)).isoformat(),
                weekday_only=demo.weekdays,
            ),
            now,
        )
        ledger.set_stop(
            s,
            demo.sender,
            False,
            expected_epoch=ledger.control(s, demo.sender).epoch,
            approval_hash=mark,
            now=now,
        )


def child(sessions, demo, item, n, *, admit=True):
    op = item["operationId"]
    now = demo.now
    oid = "followup-" + digest([op, n])[:48]
    with sessions.begin() as s:
        demo.verify(s, demo.owner)
        ledger.lock(s)
        p = s.get(Operation, op).data
        package = MessagePackage.model_validate(
            {
                **p["package"],
                "body": followups.FOLLOWUP_BODY,
                "reply": dict(
                    parent_operation_id=op, sequence=n, thread_id=p["receipt"]["threadId"]
                ),
            }
        )
        # The fake directory returns a fresh clearance over the same recorded public evidence.
        clearance = item["proof"]["clearance"]
        assert clearance["opt_out"] is False and clearance["recipient"] == package.recipient
        approval = permission(
            s,
            "sandbox-" + op,
            package,
            oid,
            now=now,
            contact_evidence={**clearance, "checked_at": now.isoformat()},
        )
        if not admit:
            return approval
        ledger.reserve(s, package, approval, now)
    return ledger.dispatch(sessions, oid, demo.transport, clock=lambda: demo.now)


def deny(call):
    try:
        call()
    except (CommunicationError, ApplicationError, ValueError):
        return
    raise AssertionError("missing follow-up gate")


def exercise(sessions, demo, item, rule, *, race=False):
    op = item["operationId"]
    parent = observed(sessions, op)
    original = parent.data
    schedule = followups.schedule(original, NOW + timedelta(days=14), rule)
    calls = len(demo.transport.calls)

    def poll():
        return consume(sessions, demo, item["key"])

    def try_child(n):
        child(sessions, demo, item, n, admit=False)

    for n, due in enumerate(schedule, 1):
        at = datetime.fromisoformat(due["due_at"])
        demo.now = at - timedelta(seconds=1)
        if n == 2:
            reset_fixture_window(sessions, demo)
        history = demo.history
        history.readable = False
        assert poll()["coverage"] == "unavailable"
        deny(lambda n=n: try_child(n))
        history.readable = True
        assert poll()["coverage"] == "confirmed zero"
        deny(lambda n=n: try_child(n))
        demo.now = at
        if race:
            message = fixture_message(parent, "Could you share additional information?")

            def inject(history=history, message=message):
                history.pages[op] = [(0, 1, [message], False)]
                assert_stopped(poll())

            demo.transport.before = inject
            deny(lambda n=n: child(sessions, demo, item, n))
            demo.transport.before = None
            assert len(demo.transport.calls) == calls
            assert_stopped(poll())
            assert counts(sessions, op) == (1, 1)
            print(
                "Reply after preparation, attempts", len(demo.transport.calls) - calls, flush=True
            )
            return
        result = child(sessions, demo, item, n)
        assert result["status"] == "accepted"
        assert (
            ledger.dispatch(
                sessions, result["operation_id"], demo.transport, clock=lambda at=at: at
            )["status"]
            == "accepted"
        )
        raw = demo.transport.observed(result["operation_id"])["resource"]
        mime = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw["raw"]))
        assert raw["threadId"] == original["receipt"]["threadId"]
        assert mime["In-Reply-To"] == mime["References"] == reference(op)
        assert mime.get_content().replace("\r\n", "\n") == followups.FOLLOWUP_BODY + "\n"
        assert len(demo.transport.calls) == calls + n
        demo.now = at + timedelta(minutes=6)
        deny(lambda n=n: try_child(n))
        with sessions() as s:
            assert (
                ledger.usage(
                    s, demo.sender, at.astimezone(IST).date().isoformat(), prospective=True
                )
                == 1
            )
    deny(lambda: try_child(3))
    demo.now = NOW + timedelta(days=15)
    deny(lambda: try_child(2))
    assert len(demo.transport.calls) == calls + 2
    assert observed(sessions, op).data["delivery"] == "unknown"
    print("Two accepted follow-ups, no third", [v["due_at"] for v in schedule], flush=True)


def measure(engine, label, call):
    from app.workbench import planner

    samples = []
    queries = []
    with patch.object(planner, "rank", side_effect=AssertionError("unexpected ranking")) as rank:
        for _ in range(6):
            counter = Counters()
            event.listen(engine, "before_cursor_execute", counter.tick)
            start = perf_counter()
            try:
                call()
            finally:
                event.remove(engine, "before_cursor_execute", counter.tick)
            samples.append((perf_counter() - start) * 1000)
            queries.append(sum(counter.counts.values()))
        assert not rank.called
    print(
        label,
        "median ms",
        round(statistics.median(samples), 2),
        "max",
        round(max(samples), 2),
        "statements",
        min(queries),
        max(queries),
        "full rankings",
        rank.call_count,
        flush=True,
    )


def run(private, net):
    for weekdays in (True, False):
        calendar_cases(private, net, weekdays)


def calendar_cases(private, net, weekdays):
    rows = [listing("case" + str(i), route="email", accepts_enquiries=True) for i in range(4)]
    with isolated(private, net) as target, ExitStack() as stack:
        c, app, _, _ = boot(stack, target, rows, net)
        candidate(c, app)
        demo = app.state.outreach_rehearsal
        sessions = fixture_sessions(app)
        demo.weekdays = weekdays
        if not weekdays:
            reset_fixture_window(sessions, demo)
        rule = followups.ACCEPTANCE_POLICY if weekdays else followups.DAILY_ACCEPTANCE_POLICY
        demo.followup_policy = rule

        def enroll(job):
            saved = create(c, app, job)
            return decision(c, decision(c, saved, "approve"), "simulate")

        positive = enroll(rows[0])
        if weekdays:
            interrupted = enroll(rows[1])
            competing = enroll(rows[2])
            pending = create(c, app, rows[3])
            interruptions(sessions, demo, interrupted)
            measure(target[0], "queue", lambda: read(c, "/outreach"))
            measure(target[0], "reopen", lambda: post(c, key=pending["key"], revision=1))
            measure(target[0], "timeline", lambda: consume(sessions, demo, interrupted["key"]))
        exercise(sessions, demo, positive, rule)
        report = evidence(app)
        assert report["followups"] == 2 and report["held"] == 0
        assert report["attempts"] == report["verified"] == (5 if weekdays else 3)
        if weekdays:
            demo.now = NOW + timedelta(days=6)
            reset_fixture_window(sessions, demo)
            exercise(sessions, demo, competing, rule, race=True)
            stack.close()
            c, app, _, _ = boot(stack, target, rows, net)
            demo = app.state.outreach_rehearsal
            demo.now = NOW + timedelta(days=10)
            sessions = fixture_sessions(app)
            assert_stopped(consume(sessions, demo, competing["key"]))
            assert counts(sessions, competing["operationId"]) == (1, 1)
            assert evidence(app)["attempts"] == 5
        assert not net
