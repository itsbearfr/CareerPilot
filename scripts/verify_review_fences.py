"""Disposable two-client admission checks. No network transport or real account."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import timedelta
from threading import Event
from uuid import uuid4

from evaluate_outreach import SIM, boot, check, create, decision, payload
from outreach_smoke import (
    NOW,
    candidate,
    client,
    fixture_sessions,
    initialize,
    isolated,
    jobs,
    post,
    read,
)


def scenario(private, network, cause):
    from app.models import RecruiterContact
    from app.outreach import execution_ledger as ledger
    from app.workbench.samples import listing

    rows = jobs() + [listing("alternate", route="email", accepts_enquiries=True)]
    with isolated(private, network, port=45493) as target, ExitStack() as stack:
        c, app, host, token = boot(stack, target, rows, network)
        demo = app.state.outreach_rehearsal
        demo.limit = 1
        doc = candidate(c, app)[1]["document_id"]
        first = decision(c, create(c, app, rows[0], doc), "approve")
        second = decision(c, create(c, app, rows[-1]), "approve")
        if cause == "withdraw":
            post(
                c,
                action="withdraw",
                key=first["key"],
                revision=first["revision"],
                operation=str(uuid4()),
            )
            assert c.post(SIM, json=payload(c, first, "simulate")).status_code == 409
            check(app, 0)
            assert decision(c, second, "simulate")["status"] == "accepted"
            check(app, 1)
            return

        paused, resume = Event(), Event()

        def fence():
            paused.set()
            assert resume.wait(30)

        recorder = demo.transport
        late = cause == "lost"
        recorder.lose_ack = late
        if late:
            recorder.after = fence
        else:
            recorder.before = fence
        action = payload(c, first, "simulate")
        with ThreadPoolExecutor(max_workers=1) as pool, client(host, token) as other:
            future = pool.submit(other.post, SIM, json=action)
            assert paused.wait(20)
            try:
                check(app, 1, int(late), 1)
                assert c.post(SIM, json=payload(c, second, "simulate")).status_code == 409
                if cause in ("stop", "lost"):
                    with fixture_sessions(app).begin() as session:
                        ledger.set_stop(session, demo.sender, now=NOW)
                if cause == "revoke":
                    host.accounts.memberships.remove(target[1])
                if cause == "expire":
                    with fixture_sessions(app).begin() as session:
                        contact = session.get(RecruiterContact, first["proof"]["id"])
                        proof = contact.details["professional_verification"]
                        contact.details = {
                            **contact.details,
                            "professional_verification": {
                                **proof,
                                "observed_at": (NOW - timedelta(days=1)).isoformat(),
                            },
                        }
                if cause == "bytes":
                    path = app.state.assistant.download(doc, "original")
                    path.write_bytes(path.read_bytes() + b"changed")
            finally:
                resume.set()
            response = future.result(timeout=20)
        if cause == "revoke":
            assert response.status_code == 401
            host.accounts.memberships.add(target[1])
        else:
            response.raise_for_status()
            assert response.json()["status"] == ("uncertain" if late else "reserved")
        check(app, 1, int(late), 1)
        assert len(recorder.calls) == int(late)
        if late:
            stack.close()
            c, app, _, _ = boot(stack, target, rows, network)
            assert c.post(SIM, json=action).json()["status"] == "uncertain"
            assert not app.state.outreach_rehearsal.transport.calls
            check(app, 1, 1, 1)
            reconcile = payload(c, first, "reconcile")
            for _ in range(2):
                assert c.post(SIM, json=reconcile).json()["status"] == "accepted"
            check(app, 1, 1)
            assert len(read(c, "/outreach")["items"]) == 2
            assert not app.state.outreach_rehearsal.transport.calls


def main():
    private = initialize()
    network = []
    for reason in ("withdraw", "expire", "bytes", "stop", "revoke", "lost"):
        scenario(private, network, reason)
        assert not network
        print(reason, "verified, external attempts", len(network), flush=True)


if __name__ == "__main__":
    main()
