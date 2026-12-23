"""Disabled, transport-injected calendar projection. No OAuth or HTTP client."""

from dataclasses import dataclass

from app.workbench.agenda import export, require
from app.workbench.planner import fingerprint


@dataclass(frozen=True)
class GoogleCalendar:
    # Owner transaction retains mappings. Only an isolated test host binds an adapter.
    account: str
    calendar: str
    enabled: bool = False

    def sync(self, book, item, now, *, grant, recording):
        from app.dashboard.ownership import revalidate

        owner = revalidate()

        def verify():
            require(
                self.enabled and grant(owner, self.account, self.calendar, "calendar.events.owned"),
                "calendar_scope_required",
            )

        verify()
        uid = fingerprint([owner, self.account, self.calendar, item["id"]])
        prior = book.get(uid)
        if prior and prior["revision"] >= item["revision"]:
            return prior
        payload = export({**item, "id": uid}, now)
        verify()
        result = recording(uid, item["revision"], payload)
        verify()
        require(result == uid)
        book[uid] = dict(id=uid, revision=item["revision"])
        return book[uid]
