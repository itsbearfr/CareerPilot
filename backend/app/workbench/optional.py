"""Injected transport contracts. No default client, token storage, webhook or scheduler."""

from datetime import timedelta

from app.workbench.drafts import Notice, reconcile
from app.workbench.insights import instant
from app.workbench.planner import fingerprint


def calendar_preview(item, state, *, scope, consented, client):
    if not consented or not scope or item.get("kind") != "interview" or not instant(item.get("at")):
        return "held"
    uid = fingerprint([scope, item["id"]])
    previous = state.get(uid, {})
    payload = dict(id=uid, summary=item["title"], start=item["at"])
    stamp = fingerprint(payload)
    if previous.get("stamp") == stamp:
        return previous["outcome"]
    if previous.get("outcome") == "unknown":
        return "unknown"
    state[uid] = dict(stamp=stamp, outcome="unknown")
    if client.preview(payload) == "validated":
        state[uid]["outcome"] = "previewed"
    return state[uid]["outcome"]


def monitor(state, client, now, *, read_granted):
    if not read_granted:
        state.update(monitoring="unknown", followups="held")
        return "unknown"
    state.update(monitoring="stale", followups="held")
    try:
        expires = instant(state.get("watch_expiration"))
        if not expires or expires <= now + timedelta(hours=24):
            renewal = client.renew()
            if not instant(renewal) or instant(renewal) <= now:
                return "stale"
            state["watch_expiration"] = renewal
        previous = state.get("cursor")
        page = client.history(previous)
        if page.get("expired"):
            page = client.recover()
        if not page.get("complete") or not page.get("cursor") or len(page["events"]) > 200:
            return "stale"
        events = [Notice.model_validate(e) for e in page["events"]]
        if reconcile(state, previous, page["cursor"], events) != "updated":
            return "stale"
        state.update(monitoring="current", checked=now.isoformat())
        return "current"
    except (TimeoutError, ConnectionError, KeyError, ValueError):
        return "stale"
