"""Disabled calendar projection. Only an explicitly scoped host can bind a transport."""

from contextlib import contextmanager
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import text

from app.dashboard.ownership import revalidate
from app.repositories.planning import PlanningState
from app.workbench.agenda import export, require
from app.workbench.planner import fingerprint


@contextmanager
def mappings(sessions, uid):
    # Separate transactions before and after I/O. Do not hold a row lock over HTTP.
    with sessions.begin() as session:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"), {"k": "calendar:" + uid}
        )
        key = "cal-" + uid[:26]
        row = session.get(PlanningState, key)
        if row:
            require(row.data.get("id") == uid, "calendar_mapping_conflict")
        book = {uid: row.data} if row else {}
        yield book
        if row is None:
            session.add(PlanningState(id=key, version=1, data=book[uid]))
        elif book[uid] != row.data:
            row.data = book[uid]
            row.version += 1


@dataclass(frozen=True)
class GoogleCalendar:
    account: str
    calendar: str
    enabled: bool = False

    def sync(self, book, item, now, *, grant, recording):
        """Legacy in-memory fixture. Production adapters must persist the intent first."""

        @contextmanager
        def borrowed(uid):
            yield book

        return self._project(borrowed, item, now, grant, recording)

    def sync_durable(self, sessions, item, now, *, grant, recording):
        """The trusted host supplies the reviewed canonical event and its workspace sessions."""
        return self._project(lambda uid: mappings(sessions, uid), item, now, grant, recording)

    def _project(self, open_book, item, now, grant, recording):
        owner = revalidate()

        def verify():
            revalidate(owner)
            require(
                self.enabled
                and self.account
                and self.calendar
                and grant(owner, self.account, self.calendar, "calendar.events.owned") is True,
                "calendar_scope_required",
            )

        verify()
        uid = fingerprint([owner, self.account, self.calendar, item["id"]])
        rev = item["revision"]
        require(type(rev) is int and rev >= 1, "invalid_revision")
        projected = {**item, "id": uid}
        payload = export(projected, now)
        # The generated ICS DTSTAMP varies between requests for the same revision.
        stamp = fingerprint(
            {k: item.get(k) for k in ("title", "kind", "date", "at", "state", "revision")}
        )
        intent = dict(id=uid, revision=rev, stamp=stamp, status="held")
        with open_book(uid) as book:
            verify()
            prior = book.get(uid)
            if prior:
                require(prior.get("status") == "confirmed", "calendar_reconciliation_required")
                if prior["revision"] >= rev:
                    require(
                        prior["revision"] != rev or prior["stamp"] == stamp,
                        "calendar_revision_conflict",
                    )
                    return dict(prior)
            book[uid] = intent
        try:
            verify()
            result = recording(uid, rev, payload)
            verify()
            require(result == uid)
            with open_book(uid) as book:
                verify()
                require(book.get(uid) == intent)
                book[uid] = dict(intent, status="confirmed")
                return dict(book[uid])
        except Exception:
            raise HTTPException(409, "calendar_reconciliation_required") from None
