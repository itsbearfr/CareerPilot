"""Staged local extraction and explicit decisions on the existing profile head."""

import os
from copy import deepcopy
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from fastapi import HTTPException, Request
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from app.assistant import documents
from app.profiles import schemas as m
from app.profiles.documents import proposals
from app.profiles.store import Conflict, active, fact, review
from app.repositories.planning import state
from app.workbench.common import Strict, clock, history


def enabled():
    if os.environ.get("CAREERPILOT_AURORA_STUDIO", "1") != "1":
        raise HTTPException(404, "studio_disabled")


class Measurement(Strict):
    statistic: m.Short
    start: m.Short
    end: m.Short
    unit: m.Short
    workload: m.Short
    environment: m.Short
    linked: bool = False

    def sentence(self):
        return (
            f"{self.statistic} changed from {self.start} {self.unit} to {self.end} {self.unit} "
            f"in {self.environment} on {self.workload}"
        )


class Entry(Strict):
    kind: m.Kind
    value: m.Text
    decision: Literal["confirm", "propose"] = "propose"
    replaces: m.Short | None = None
    span: int | None = Field(None, ge=0)
    dates: m.Short | None = None
    scope: m.Short | None = None
    contribution: m.Text | None = None
    responsibilities: m.Text | None = None
    technologies: m.Names = []
    teamTools: m.Names = []
    achievements: m.Names = []
    links: list[m.Link] = Field(default_factory=list, max_length=8)
    metric: Measurement | None = None


class Commit(Strict):
    expected_version: int = Field(ge=1)
    source: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")
    approveBase: bool = False
    entries: list[Entry] = Field(default_factory=list, max_length=100)
    retire: dict[str, Literal["withdrawn", "disputed"]] = Field(
        default_factory=dict, max_length=100
    )


class Repository(Strict):
    name: str = Field(pattern=r"^[\w-]{1,39}/[\w-][\w.-]{0,99}$")
    revision: str = Field(pattern="^[a-f0-9]{40}$")
    path: Literal["README.md", "README.txt"] = "README.md"


def repository(selected, reader=None):
    """Private composition hook. No outbound transport or account enumeration."""
    if reader is None:
        raise HTTPException(404, "repository_reader_disabled")
    body = reader(selected.name, selected.revision, selected.path, 32768)
    if not body or len(body) > 32768:
        raise Conflict("repository_unavailable")
    import json

    try:
        data = json.loads(body)
        if (
            data["name"] != selected.name
            or data["revision"] != selected.revision
            or data["path"] != selected.path
            or not isinstance(data["text"], str)
        ):
            raise Conflict("repository_changed")
        return dict(
            origin=selected.model_dump(),
            fork=bool(data.get("fork")),
            excerpts=[s[:400] for s in data["text"].splitlines()[:30] if s.strip()],
            warning="Repository text only. Verify your own contribution separately.",
        )
    except (KeyError, TypeError, json.JSONDecodeError, UnicodeError):
        raise Conflict("invalid_repository_record") from None


def sources(data):
    return data.get("workbench", {}).get("studioSources", {})


def original(workspace, key, source):
    path = Path(workspace.root) / (key + source["suffix"])
    if path.is_symlink() or not path.is_file() or path.stat().st_size > workspace.upload_limit:
        raise Conflict("original_unavailable")
    raw = path.read_bytes()
    if documents.sha(raw) != key:
        raise Conflict("original_changed")
    return raw


def inspect(app, raw, name):
    ws = app.state.assistant
    key = documents.sha(raw)
    suffix = Path(name).suffix.lower()
    prior = sources(history(app)).get(key)
    if prior:
        original(ws, key, prior)
        return prior
    try:
        parsed = documents.extract_bounded(raw, "cv" + suffix, ws.upload_limit, detailed=True)
    except ValueError:
        raise HTTPException(422, "unsafe_or_unreadable_enter_manually") from None
    pages = parsed["pages"] + parsed["anchors"]
    # Assign each excerpt its original position, including repeated table cells.
    rows = []
    for f in proposals(parsed, key, []):
        ref = f.reference.split(" · ", 1)[1]
        candidates = [
            i
            for i, p in enumerate(pages)
            if f.quote in p["text"] and (p["reference"] == ref or ref == "document link")
        ]
        if candidates:
            rows.append(dict(kind=f.kind, value=f.value, span=candidates[0], status="proposed"))
    with app.state.sessions.begin() as s:
        row = state(s)
        local = deepcopy(row.data.get("workbench", {}))
        records = local.setdefault("studioSources", {})
        if key in records:
            return records[key]
        if len(records) >= 20:
            raise Conflict("studio_source_limit")
        try:
            documents.write_original(ws.root, raw, "cv" + suffix)
        except (ValueError, OSError):
            raise Conflict("original_unavailable") from None
        item = dict(
            source=key,
            number=len(records) + 1,
            suffix=suffix,
            pages=pages,
            proposals=rows,
            warnings=parsed["warnings"],
            status=parsed["extraction_status"],
        )
        records[key] = item
        row.data = {**row.data, "workbench": local}
        row.version += 1
        return item


def record(entry, src):
    quote = None
    ref = "Manual confirmation"
    if entry.span is not None:
        if not src or entry.span >= len(src["pages"]):
            raise Conflict("unknown_source_span")
        page = src["pages"][entry.span]
        ref = f"Source {src['number']} · {page['reference']}"
        quote = page["text"][:1500]
    project = None
    fields = (
        entry.contribution,
        entry.responsibilities,
        entry.technologies,
        entry.teamTools,
        entry.achievements,
        entry.links,
        entry.metric,
    )
    if entry.kind == "project":
        if any(fields) and not (entry.scope and entry.contribution):
            raise Conflict("confirm_actor_and_scope")
        measurement = entry.metric.sentence() if entry.metric else None
        project = m.Project(
            contributions=entry.contribution,
            responsibilities=entry.responsibilities,
            technologies=entry.technologies,
            achievements=entry.achievements,
            links=entry.links,
            metrics=[measurement] if measurement else [],
            supporting_evidence=measurement or entry.contribution or quote,
            domain=entry.scope,
        )
    elif any(fields):
        raise Conflict("project_only_fields")
    # Explicit transcriptions/corrections are user statements. Preserve the raw excerpt separately.
    return fact(
        m.Claim(kind=entry.kind, value=entry.value, project=project),
        reference=ref,
        quote=quote,
        replaces=entry.replaces,
    )


def commit(app, req):
    def amend(s, view, snap):
        row = state(s)
        data = row.data
        src = sources(data).get(req.source)
        if (req.source and not src) or view.onboarding.origin == "demo":
            raise Conflict("unknown_review_source")
        if not (req.entries or req.retire or req.approveBase):
            raise Conflict("empty_review")
        ws = app.state.assistant
        if src:
            raw = original(ws, req.source, src)
        if req.approveBase:
            if not src or src["status"] != "readable":
                raise Conflict("readable_source_required")
            if data.get("assistant", {}).get("base_id") == req.source:
                raise Conflict("base_already_active")
            pages = src["pages"]
            text = "\n".join(p["text"] for p in pages)
            parsed = dict(
                text=text,
                pages=pages,
                sections=documents.sections(text),
                extraction_status="readable",
                ocr="not_enabled",
                links=[p["text"] for p in pages if "link" in p["reference"]],
            )
            try:
                doc = ws.register_document(raw, "cv" + src["suffix"], "cv", parsed, session=s)
                if doc["kind"] != "cv" or doc["id"] != req.source:
                    raise Conflict("document_identity_conflict")
                ws.approve_base(req.source, req.source, True, session=s)
            except ValueError:
                raise Conflict("base_unavailable") from None
            if not any(r.sha256 == req.source for r in view.resumes):
                if len(view.resumes) >= 100:
                    raise Conflict("resume_limit")
                app.state.profiles.add_resume(s, len(view.resumes) + 1, req.source, "upload")
        local = deepcopy(row.data.get("workbench", {}))
        notes = local.setdefault("studioNotes", {})
        for uid, status in req.retire.items():
            old = next(
                (f for f in snap.facts if f.id == uid and (active(f) or f.status == "proposed")),
                None,
            )
            if not old:
                raise Conflict("stale_fact")
            old.status = "rejected"
            old.updated_at = clock()
            notes.setdefault(uid, {})["retired"] = status
        for entry in req.entries:
            item = record(entry, src)
            if entry.replaces and not any(
                active(f) and f.id == entry.replaces and f.kind == entry.kind for f in snap.facts
            ):
                raise Conflict("invalid_replacement")
            snap.facts.append(item)
            notes[item.id] = dict(
                source=req.source if entry.span is not None else None,
                revision=view.revision + 1,
                **entry.model_dump(include={"span", "dates", "scope", "metric", "teamTools"}),
            )
            if entry.decision == "confirm":
                review(
                    snap,
                    m.Review(
                        expected_version=view.version,
                        decisions=[m.Decision(id=item.id, action="confirm")],
                    ),
                )
        row.data = {**row.data, "workbench": local}
        row.version += 1

    return app.state.profiles.change(req, amend=amend)


def install(router, app):
    from app.workbench import scan

    path = "/studio/library"

    @router.post(path + "/scan")
    def read_scan(req: scan.Request):
        enabled()
        return scan.preview(app, req.source)

    @router.get(path)
    def library():
        enabled()
        data = history(app)
        local = data.get("workbench", {})
        view = app.state.profiles.read()
        base = data.get("assistant", {}).get("base_id")
        drafts = local.get("studio", [])
        reader = getattr(app.state, "studio_repository_reader", None)
        return dict(
            profile=view,
            scanEnabled=scan.allowed(app),
            repository=reader.selection if getattr(reader, "available", lambda: False)() else None,
            base=base,
            notes=local.get("studioNotes", {}),
            sources=list(sources(data).values()),
            affected=len(drafts) + len(local.get("studioVersions", [])),
        )

    @router.post(path + "/inspect")
    async def upload(request: Request):
        enabled()
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > app.state.assistant_upload_limit:
                raise HTTPException(413, "document_size_limit")
            raw.extend(chunk)
        return await run_in_threadpool(
            inspect, app, bytes(raw), unquote(request.headers.get("x-document-name", ""))
        )

    @router.post(path + "/review")
    def decide(req: Commit):
        enabled()
        return commit(app, req)

    @router.post(path + "/repository")
    def read_repo(req: Repository):
        enabled()
        return repository(req, getattr(app.state, "studio_repository_reader", None))
