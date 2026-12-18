"""Authenticated product routes; no caller-provided URLs, SQL or execution tools."""

from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import Field

from app.applications.domain import digest
from app.assistant import notifications
from app.assistant.documents import MAX_UPLOAD
from app.assistant.service import Workspace
from app.matching.schemas import StrictModel


@lru_cache(maxsize=1)
def local_embeddings():
    try:
        from app.intelligence.semantic import LocalEmbeddings

        return LocalEmbeddings()
    except (OSError, ValueError, ImportError):
        return None


class Chat(StrictModel):
    question: str = Field(min_length=1, max_length=3000)
    context_id: str | None = Field(default=None, max_length=2000)
    operation_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{16,100}$")
    conversation_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{16,100}$")


class Approval(StrictModel):
    document_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    reviewed_changes: bool = False


class Generate(StrictModel):
    job_id: str = Field(min_length=1, max_length=2000)
    operation_id: str = Field(min_length=8, max_length=100)


class TextSource(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    text: str = Field(min_length=30, max_length=80000)


class Notice(StrictModel):
    action: str = Field(pattern=r"^(test|acknowledge|preferences|claim)$")
    id: str = Field(default="", max_length=200)
    hours: list[int] = Field(default_factory=lambda: [24, 1], max_length=4)


def install(app, sessions, profile, config=None):
    config = config or {}
    limit = int(config.get("upload_limit_bytes", MAX_UPLOAD))
    if not 1024 <= limit <= 16 * 1024 * 1024:
        raise ValueError("upload_limit_configuration")
    app.state.assistant_upload_limit = limit
    root = Path(
        config.get("storage_root")
        or Path(__file__).resolve().parents[3]
        / "private/document_library"
        / sessions.kw["bind"].url.database
    )
    workspace = Workspace(
        sessions,
        root,
        profile=profile,
        catalog=app.state.catalog,
        outreach_sessions=config.get("outreach_sessions"),
        operations_sessions=config.get("operations_sessions"),
        outreach_command=config.get("outreach_command"),
        model_config_path=config.get("model_config_path"),
    )
    app.state.assistant = workspace

    def refresh_catalog():
        reader = config.get("catalog_reader")
        if reader is not None:
            rows, status = reader.snapshot()
            app.state.catalog = workspace.catalog = rows
            app.state.catalog_status = status

    app.state.refresh_catalog = refresh_catalog
    workspace.upload_limit = limit
    if config.get("approved_asset"):
        asset = config["approved_asset"]
        workspace.seed_approved(
            Path(asset["path"]).read_bytes(), asset["filename"], asset["sha256"]
        )
    workspace.embedder = local_embeddings()

    def invoke(fn, *args):
        try:
            refresh_catalog()
            return fn(*args)
        except (ValueError, KeyError) as exc:
            code = str(exc)
            raise HTTPException(
                409,
                code
                if len(code) < 160 and not any(c in code for c in "\n\\/")
                else "document_operation_failed",
            ) from None

    @app.get("/api/product/assistant")
    def overview():
        refresh_catalog()
        data = workspace.read()
        from app.assistant.documents import comparison
        from app.opportunities.projections import relevant

        base = data.get("documents", {}).get(data.get("base_id"), {})
        for row in data.get("documents", {}).values():
            if row["kind"] == "cv":
                row["comparison"] = comparison(row["text"], base.get("text", ""))
                row["compared_to_base_id"] = data.get("base_id")

        return {
            **data,
            "job_options": [
                {
                    "id": j["application_url"],
                    "title": j["company"] + " — " + j["title"],
                    "full_jd": len(j.get("description") or "") >= 200,
                }
                for j in workspace.catalog
                if relevant(j)
            ][:200],
            "model": {
                "provider": workspace.intelligence.config.provider,
                "name": workspace.intelligence.config.model,
                "local_only": workspace.intelligence.config.provider == "local",
                "available": workspace.intelligence.provider is not None,
                "private_remote_authorized": (
                    workspace.intelligence.config.private_remote_authorized
                ),
                "typed_chat_authorized": workspace.intelligence.config.typed_chat_authorized,
                "note": "Embeddings are retrieval only, not a generative model.",
            },
            "embedding_available": workspace.embedder is not None,
            "chat_outreach_connected": workspace.outreach_command is not None,
            "conversation_context_enabled": True,
            "upload_limit_bytes": limit,
            "application_automation": "parked",
            "checked_at": datetime.now(UTC).isoformat(),
        }

    @app.post("/api/product/assistant/chat")
    def chat(body: Chat):
        return invoke(
            workspace.chat, body.question, body.context_id, body.operation_id, body.conversation_id
        )

    @app.post("/api/product/assistant/upload")
    async def upload(request: Request):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > limit:
                raise HTTPException(413, "document_size_limit")
        filename = unquote(request.headers.get("x-document-name", ""))
        kind = request.headers.get("x-document-kind", "cv")
        return invoke(workspace.upload, bytes(content), filename, kind)

    @app.post("/api/product/assistant/jd")
    def paste(body: TextSource):
        key = digest([body.title, body.text])

        def save(data):
            data.setdefault("documents", {}).setdefault(
                key,
                {
                    "id": key,
                    "sha256": digest(body.text),
                    "filename": body.title,
                    "kind": "jd",
                    "text": body.text,
                    "status": "user_pasted_job_description",
                    "extraction_status": "readable",
                    "version": len(data["documents"]) + 1,
                    "uploaded_at": datetime.now(UTC).isoformat(),
                    "pages": [{"reference": "pasted JD", "text": body.text}],
                },
            )
            return data["documents"][key]

        return workspace.change(save)

    @app.post("/api/product/assistant/base")
    def base(body: Approval):
        return invoke(workspace.approve_base, body.document_id, body.sha256, body.reviewed_changes)

    @app.post("/api/product/assistant/generate")
    def generate(body: Generate):
        return invoke(workspace.generate, body.job_id, body.operation_id)

    @app.get("/api/product/assistant/explain")
    def explain(job_id: str):
        return invoke(workspace.explain, job_id)

    @app.get("/api/product/assistant/documents/{key}")
    def document(key: str):
        row = workspace.read().get("documents", {}).get(key)
        if row is None:
            raise HTTPException(404, "document_not_found")
        return row

    @app.get("/api/product/assistant/download/{key}/{kind}")
    def download(key: str, kind: str):
        path = invoke(workspace.download, key, kind)
        return FileResponse(
            path,
            filename="CareerPilot-resume" + path.suffix,
            headers={
                "Content-Disposition": 'attachment; filename="CareerPilot-resume'
                + path.suffix
                + '"'
            },
        )

    @app.get("/api/product/assistant/operations")
    def operations():
        return workspace.operations()

    @app.get("/api/product/assistant/alerts")
    def alerts():
        return {
            "alerts": workspace.alerts(),
            "checked_at": datetime.now(UTC).isoformat(),
            "local_runtime_required": True,
            "dashboard_open_for_browser_notifications": True,
        }

    @app.post("/api/product/assistant/alerts")
    def notice(body: Notice):
        def update(data):
            if body.action == "test":
                if len(body.id) < 8:
                    raise ValueError("test_operation_identity_required")
                return {"id": notifications.test_alert(data, body.id), "test": True}
            if body.action == "preferences":
                if not body.hours or any(h not in {1, 2, 4, 12, 24, 48} for h in body.hours):
                    raise ValueError("supported_reminder_offsets_required")
                data["reminder_hours"] = sorted(set(body.hours), reverse=True)
                return {"hours": data["reminder_hours"]}
            item = data.get("alerts", {}).get(body.id)
            if not item:
                raise ValueError("alert_not_found")
            if body.action == "claim":
                permitted = (
                    not item.get("browser_claimed")
                    and not item.get("acknowledged")
                    and not item.get("superseded")
                    and datetime.fromisoformat(item["due_at"]) <= datetime.now(UTC)
                )
                if permitted:
                    item["browser_claimed"] = datetime.now(UTC).isoformat()
                return {"id": body.id, "claimed": permitted}
            item["acknowledged"] = True
            return {"id": body.id, "acknowledged": True}

        return invoke(workspace.change, update)
