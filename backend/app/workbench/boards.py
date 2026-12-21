"""Durable, workspace-bound refresh decisions for the connected workbench."""

import time
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.adapters.base import SourceError
from app.adapters.board_refresh import BoardRead
from app.adapters.public_boards import DENIED_ASHBY
from app.applications.domain import digest
from app.core.config import SourceFile
from app.dashboard.ownership import namespace, revalidate
from app.repositories.jobs import BusySource, CoolingDown, JobRepository
from app.repositories.planning import PlanningState, state
from app.services.discovery import discover
from app.workbench.board_data import observe
from app.workbench.common import Strict
from app.workbench.freehire_pilot import ID as PILOT_ID


def station(source):
    board = ("eu:" if source.region == "eu" else "") + source.board
    return f"{source.adapter}:{board}:{source.mode}"


def slot(source):
    return "board-" + digest(station(source))[:24]


class BoardAccess:
    """Server-only configuration. No runtime changes to source permissions."""

    def __init__(
        self,
        sources,
        *,
        permitted=(),
        enabled=False,
        transport=None,
        cooldown=60,
        clock=time.time,
        pilot=None,
    ):
        configs = SourceFile(sources=sources).sources
        self.sources = {s.id: s.model_copy(deep=True) for s in configs}
        if len({station(s) for s in configs}) != len(configs):
            raise ValueError("duplicate_board")
        if transport is not None and (
            type(transport) is not httpx.MockTransport or any(s.mode != "fixture" for s in configs)
        ):
            raise ValueError("fixture_transport_required")
        self.pilot = pilot
        if pilot and set(self.sources) != {PILOT_ID}:
            raise ValueError("single_source_required")
        self.enabled = enabled
        self.transport = transport
        self.permitted = frozenset(permitted)
        self.cooldown = max(60, cooldown)
        self.clock = clock

    @classmethod
    def recorded(cls, sources, handler, **kwargs):
        return cls(
            sources,
            permitted=[s.id for s in sources],
            enabled=True,
            transport=httpx.MockTransport(handler),
            **kwargs,
        )

    def reason(self, source):
        if source.adapter == "github_tracker":
            return "written_permission_required"
        if source.adapter == "ashby" and source.board.lower() in DENIED_ASHBY:
            return "previously_denied_source"
        if not self.enabled:
            return "disabled"
        if source.id not in self.permitted:
            return "not_permitted"
        if (
            source.id != PILOT_ID
            and self.transport is None
            and source.adapter == "freehire"
            and source.board == "india"
        ):
            return "dedicated_session_required"
        if source.id == PILOT_ID:
            if not self.pilot or self.cooldown != 60:
                return "dedicated_session_required"
            problem = self.pilot.reason(source, self.transport is not None)
            if problem:
                return problem
        if self.transport is None:
            if source.mode != "live" or not source.live_enabled:
                return "disabled"
            if not source.permission_reference or not source.provenance:
                return "permission_reference_required"
        elif source.mode != "fixture":
            return "not_permitted"
        return None


class Request(Strict):
    source: str = Field(pattern=r"^[a-z0-9_-]{1,64}$")
    operation: str = Field(
        pattern=r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$"
    )


def stamp(epoch):
    return datetime.fromtimestamp(epoch, UTC).isoformat() if epoch else None


def summary(source, access, data):
    now = access.clock()
    blocked = access.reason(source)
    last = data.get("last", {})
    if last.get("error") in {
        "robots_disallowed",
        "http_401",
        "http_403",
        "http_451",
        "unapproved_or_blocked_public_source",
        "public_get_only",
        "journal_review_required",
    }:
        blocked = blocked or "source_access_blocked"
    if last and access.pilot:
        blocked = blocked or "pilot_spent"
    busy = last.get("status") == "running" and last["until"] > now
    expired = last.get("status") == "running" and not busy
    due = data.get("next", 0)
    status = "interrupted" if expired else last.get("status", "never_checked")
    return dict(
        id=source.id,
        launchOperation=access.pilot.operation if access.pilot else None,
        company=source.company,
        board=source.board,
        region=source.region,
        provider=source.adapter,
        mode="recorded" if access.transport else source.mode,
        permitted=not blocked,
        canRefresh=not blocked and not busy and due <= now,
        reason=blocked or ("busy" if busy else "cooldown" if due > now else None),
        lastAttempt=stamp(last.get("started")),
        lastSuccess=stamp(data.get("success")),
        nextAllowed=stamp(due),
        status=status,
        operation=last.get("operation") if busy else None,
        error="interrupted" if expired else last.get("error"),
        outcome=last.get("result"),
        coverage=last.get("coverage", "unknown"),
    )


def record(s, key):
    row = s.get(PlanningState, key)
    if row is None:
        row = PlanningState(id=key, version=1, data={})
        s.add(row)
    return row


def action_key(body):
    return "op-" + digest(body.operation)[:27]


def binding(app, source):
    access = app.state.boards
    values = [namespace(app.state.principal), source.model_dump(), access.cooldown]
    if access.pilot:
        values.extend([access.pilot.owner, access.pilot.fingerprint])
    return digest(values)


def check(app, source, fingerprint):
    revalidate(namespace(app.state.principal))
    access = app.state.boards
    if (
        not access
        or access.sources.get(source.id) != source
        or access.reason(source)
        or (access.pilot and access.pilot.owner != namespace(app.state.principal))
        or binding(app, source) != fingerprint
    ):
        raise HTTPException(409, "board_access_changed")


def reserve(app, body, source):
    access = app.state.boards
    now = access.clock()
    if access.pilot and body.operation != access.pilot.operation:
        raise HTTPException(409, "pilot_operation_required")
    fingerprint = binding(app, source)
    with app.state.sessions.begin() as s:
        check(app, source, fingerprint)
        state(s)  # Same short planning lock as manual captures and watches.
        op = record(s, action_key(body))
        if op.data:
            if op.data["binding"] != fingerprint or op.data["operation"] != body.operation:
                raise HTTPException(409, "operation_conflict")
            previous = op.data
            if previous["status"] == "running" and previous["until"] <= now:
                previous = {**previous, "status": "interrupted"}
            return None, dict(previous.get("result", {}), status=previous["status"], replayed=True)
        current = record(s, slot(source))
        info = summary(source, access, current.data)
        if not info["canRefresh"]:
            raise HTTPException(409, info["reason"])
        JobRepository(s).claim(
            station(source), source.id, datetime.now(UTC), access.cooldown, source.mode == "live"
        )
        lease = dict(
            operation=body.operation,
            binding=fingerprint,
            token=str(uuid4()),
            started=now,
            until=now + source.max_run_seconds + 15,
            status="running",
        )
        op.data = lease
        current.data = {**current.data, "last": lease, "next": now + access.cooldown}
        return lease, None


def current_lease(s, app, body, source, lease):
    check(app, source, lease["binding"])
    current = s.get(PlanningState, slot(source), populate_existing=True)
    last = current.data["last"]
    if (
        last["token"] != lease["token"]
        or last["status"] != "running"
        or app.state.boards.clock() >= last["until"]
    ):
        raise HTTPException(409, "expired_board_claim")
    return current


@dataclass(frozen=True)
class ReadLimits:
    # The worker needs no discovery credential or database URL.
    source_cooldown_seconds: int
    request_min_interval_seconds: float
    request_attempts: int = 1


def execute(app, body, source, lease):
    access = app.state.boards
    sessions = app.state.sessions
    settings = ReadLimits(access.cooldown, source.min_interval_seconds)

    def verify():
        with sessions() as s:
            current_lease(s, app, body, source, lease)

    directory = app.state.assistant.root / "board-reads" / slot(source)
    reader = BoardRead(access, settings, directory, verify, started=lease["started"])
    result = {}

    def finish(s, run_id, batch, counts, error):
        plan = state(s)
        current = current_lease(s, app, body, source, lease)
        payload = deepcopy(current.data)
        evidence = counts.get("source_evidence", {})
        coverage = "unknown" if error else evidence.get("coverage", "unknown")
        now = access.clock()
        delay = max(access.cooldown, min(31536000, evidence.get("retrySeconds", 0)))
        bounded = coverage == "bounded_search"
        status = (
            "failed"
            if error
            else (
                "sample"
                if bounded and not batch.skipped
                else "partial"
                if coverage != "complete"
                else "succeeded"
            )
        )
        result.update(
            attempts=reader.attempts,
            run=run_id,
            status=status,
            coverage=coverage,
            requests=reader.requests,
            failed=int(bool(error)),
        )
        if not error:
            changes = observe(s, plan, payload, source, batch, counts, now)
            counts["changes"] = changes
            result.update(
                {k: counts[k] for k in ("received", "inserted", "skipped")},
                existing=counts["updated"],
                **{k: v for k, v in changes.items() if isinstance(v, int)},
            )
            if source.adapter in {"greenhouse", "freehire"}:
                result.update(
                    valid=len(batch.jobs),
                    reportedTotal=evidence.get("reported_total"),
                    totalStatus=evidence.get("total_status", "unknown"),
                    responseCoverage="partial" if batch.skipped else "parsed",
                    qualifying=len({j.external_id for j in batch.jobs}) - changes["filtered"],
                )
            if coverage == "complete":
                payload["success"] = now
        else:
            result["error"] = str(error)
        last = {
            **lease,
            **dict(
                status=result["status"], result=result, coverage=coverage, error=result.get("error")
            ),
        }
        current.data = {**payload, "next": now + delay, "last": last}
        s.get(PlanningState, action_key(body)).data = last
        warnings = set(plan.data.get("boardWarnings", []))
        if result["status"] in {"succeeded", "sample"}:
            warnings.discard(source.id)
        else:
            warnings.add(source.id)
        plan.data = {**plan.data, "boardWarnings": sorted(warnings)}
        plan.version += 1

    try:
        discover(source, reader, sessions, settings, on_result=finish)
    except SourceError:
        if not result:
            raise
    return result


def install(router, app):
    @router.get("/boards")
    def boards():
        access = app.state.boards
        if not access:
            return dict(boards=[], notifications=[])
        if access.pilot and access.pilot.owner != namespace(app.state.principal):
            raise HTTPException(403, "pilot_owner_changed")
        with app.state.sessions() as s:
            keys = [slot(source) for source in access.sources.values()]
            rows = {
                r.id: r.data
                for r in s.scalars(
                    select(PlanningState).where(PlanningState.id.in_([*keys, "operator"]))
                )
            }
        local = rows.get("operator", {}).get("workbench", {})
        return dict(
            boards=[summary(v, access, rows.get(slot(v), {})) for v in access.sources.values()],
            notifications=[
                a
                for a in local.get("boardAlerts", [])
                if a["source"] in access.sources and a["recorded"] == bool(access.transport)
            ][-30:][::-1],
        )

    def resolve(body):
        access = app.state.boards
        source = access.sources.get(body.source) if access else None
        if not source or access.reason(source):
            raise HTTPException(403, "board_unavailable")
        return source.model_copy(deep=True)

    @router.post("/boards/refresh")
    def refresh(body: Request):
        source = resolve(body)
        try:
            lease, previous = reserve(app, body, source)
            if previous is not None:
                return previous
            return execute(app, body, source, lease)
        except (BusySource, CoolingDown):
            raise HTTPException(409, "board_busy_or_cooling") from None

    @router.post("/boards/cancel")
    def cancel(body: Request):
        source = resolve(body)
        with app.state.sessions.begin() as s:
            state(s)
            row = s.get(PlanningState, slot(source))
            last = row.data["last"] if row else {}
            if last.get("operation") != body.operation or last["status"] != "running":
                raise HTTPException(409, "no_pending_refresh")
            check(app, source, last["binding"])
            cancelled = {**last, "status": "cancelled"}
            row.data = {**row.data, "last": cancelled}
            s.get(PlanningState, action_key(body)).data = cancelled
        return {"status": "cancelled"}


def offline_boards():
    """Opt-in workbench demonstration using only the original synthetic registry."""
    import json
    from pathlib import Path

    from app.adapters.standing import urls_for

    root = Path(__file__).resolve().parents[3]
    configs = []
    for name in ("sources.json", "sources_expansion.example.json"):
        catalog = SourceFile.model_validate_json((root / "config" / name).read_bytes())
        configs.extend(
            s
            for s in catalog.sources
            if s.mode == "fixture"
            and s.id in {"demo-greenhouse", "synthetic-lever", "synthetic-ashby"}
        )
    files = {urls_for(s)[0]: s.adapter for s in configs}

    def recorded(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        provider = files[str(request.url)]
        payload = json.loads((root / "backend/fixtures" / (provider + ".json")).read_bytes())
        return httpx.Response(200, json=payload)

    return BoardAccess.recorded(configs, recorded)
