"""Atomic, private artifact publication. Only reviewed PDFs join the existing registry."""

import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Literal

from fastapi import Response
from pydantic import Field
from sqlalchemy import select

from app.assistant.documents import sha
from app.dashboard.ownership import revalidate
from app.models import Application, ApplicationHistory
from app.repositories.planning import state
from app.workbench import formats, library, review, tailoring
from app.workbench.common import Strict, history
from app.workbench.planner import fingerprint
from app.workbench.tailoring import require

MIME = dict(
    pdf="application/pdf",
    docx="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    tex="application/x-tex",
    txt="text/plain",
)


class Publish(Strict):
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    binding: str = Field(pattern=r"^[a-f0-9]{64}$")


def files(data):
    return data.get("workbench", {}).get("studioExports", {})


def read(root, entry, fmt):
    root = Path(root).resolve()
    path = root / (entry["sha256"] + "." + fmt)
    require(
        path.parent == root
        and not path.is_symlink()
        and path.is_file()
        and path.stat().st_size == entry["size"],
        "artifact_unavailable",
    )
    raw = path.read_bytes()
    require(sha(raw) == entry["sha256"], "artifact_changed")
    return raw


def finalize(root, raw, fmt):
    # A private sibling and a non-replacing link. Rollback can leave only complete,
    # unreachable content, safely reusable by an identical retry.
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    digest = sha(raw)
    path = root / (digest + "." + fmt)
    entry = dict(sha256=digest, size=len(raw))
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as stream:
            tmp = Path(stream.name)
            try:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            try:
                os.link(tmp, path)
            except FileExistsError:
                pass
        finally:
            tmp.unlink(missing_ok=True)
    read(root, entry, fmt)
    return entry


class PrivateObjects:
    """Optional S3-compatible transfer, with an injected private client only."""

    def __init__(self, client, bucket, owner, expires, authorize, now):
        self.client = client
        self.bucket = bucket
        self.owner = owner
        self.expires = expires
        self.authorize = authorize
        self.now = now

    def key(self, entry):
        require(
            os.getenv("CAREERPILOT_STUDIO_PRIVATE_OBJECTS") == "1"
            and self.now() < self.expires
            and self.authorize() == self.owner,
            "object_access_denied",
        )
        return "private/" + fingerprint([self.owner, entry["sha256"]])

    def put(self, entry, raw):
        key = self.key(entry)
        require(sha(raw) == entry["sha256"] and len(raw) == entry["size"])
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=raw,
            ACL="private",
            ServerSideEncryption="AES256",
            IfNoneMatch="*",
            Expires=self.expires,
        )
        self.key(entry)

    def get(self, entry):
        obj = self.client.get_object(Bucket=self.bucket, Key=self.key(entry))
        try:
            raw = obj["Body"].read(entry["size"] + 1)
        finally:
            obj["Body"].close()
        self.key(entry)
        require(len(raw) == entry["size"] and sha(raw) == entry["sha256"], "private_object_changed")
        return raw


def manifest(data, uid):
    item = files(data).get(uid)
    require(
        item
        and item["version"] == uid
        and item["checksum"] == fingerprint({k: v for k, v in item.items() if k != "checksum"}),
        "unknown_export",
    )
    return item


def publish(app, req, *, on_commit=None):
    from sqlalchemy import text as sql

    library.enabled()
    ws = app.state.assistant
    with app.state.sessions.begin() as s:
        if on_commit:
            s.execute(sql("SET LOCAL statement_timeout = '10s'"))
        row = state(s)
        local = deepcopy(row.data.get("workbench", {}))
        book = local.setdefault("studioExports", {})
        item = tailoring.saved(local, req.version)
        require(item["page"]["binding"] == req.binding)
        if req.version in book:
            old = manifest(row.data, req.version)
            for fmt, entry in old["files"].items():
                read(ws.root, entry, fmt)
            if on_commit:
                on_commit(s)
            return old
        app.state.profiles.lock(s)
        view = app.state.profiles.read_in(s)
        page = tailoring.validated(app, s, row.data, item, view)
        if page["base"]:
            try:
                ws.download(page["base"]["sha256"], "original")
            except (OSError, ValueError):
                require(False, "base_changed")
        payload = formats.render(page["blocks"])
        require(len(payload["pdf"]) <= 5_000_000)
        entries = {fmt: finalize(ws.root, raw, fmt) for fmt, raw in payload.items()}
        library.enabled()
        revalidate()
        tailoring.validated(app, s, row.data, item, view)
        key = entries["pdf"]["sha256"]
        text = payload["txt"].decode()
        info = ws.register_document(
            payload["pdf"],
            "resume.pdf",
            "cv",
            dict(text=text, pages=[], extraction_status="readable", ocr="not_enabled", links=[]),
            session=s,
        )
        require(info["id"] == key and info["kind"] == "cv" and info["file"] == key + ".pdf")
        resume = next((r for r in view.resumes if r.sha256 == key), None)
        number = resume.version if resume else len(view.resumes) + 1
        if not resume:
            require(number <= 100)
            app.state.profiles.add_resume(s, number, key, "upload")
        result = dict(
            version=item["id"],
            number=item["number"],
            role=page["role"],
            preset=page["preset"],
            base=page["base"],
            binding=req.binding,
            profile=page["revision"],
            job=page["jobRevision"],
            config=dict(template=formats.VERSION, font=formats.font()[0]),
            files=entries,
            cv=number,
        )
        result["checksum"] = fingerprint(result)
        book[item["id"]] = result
        row.data = {**row.data, "workbench": local}
        row.version += 1
        if on_commit:
            on_commit(s)
        return result


def attachments(app):
    with app.state.sessions() as s:
        local = history(app).get("workbench", {})
        items = []
        for r in review.reviews(local).values():
            prior = local.get("studioAttachmentHistory", {}).get(r["key"], [])
            for old in [*prior, r]:
                attachment = old.get("attachment")
                if attachment:
                    items.append(
                        dict(
                            label=r["company"] + " · review " + str(old["revision"]),
                            version=str(attachment["version"]),
                            sha256=attachment["sha256"],
                            package=old.get("packageHash") or old["binding"],
                        )
                    )
        for a in s.scalars(select(Application).where(Application.package.is_not(None))):
            resume = (a.package or {}).get("resume") or {}
            if not resume.get("sha256"):
                continue
            # Attach only events with the very same package. Never infer old bytes by version.
            for event in s.scalars(select(ApplicationHistory).filter_by(application_id=a.id)):
                if event.result.get("package_hash") == a.package.get(
                    "package_hash"
                ) and a.package.get("package_hash"):
                    items.append(
                        dict(
                            label=a.company + " · " + event.action + " v" + str(event.version),
                            version=resume["version"],
                            sha256=resume["sha256"],
                            package=a.package["package_hash"],
                        )
                    )
        return items


def install(router, app):
    path = "/studio/export"

    @router.post(path)
    def export(req: Publish):
        return publish(app, req)

    @router.get(path)
    def ledger():
        data = history(app)
        return dict(
            versions=[manifest(data, key) for key in files(data)], attachments=attachments(app)
        )

    @router.get(path + "/{uid}/{fmt}")
    def download(uid: str, fmt: Literal["pdf", "docx", "tex", "txt"]):
        item = manifest(history(app), uid)
        raw = read(app.state.assistant.root, item["files"][fmt], fmt)
        revalidate()
        return Response(
            raw,
            media_type=MIME[fmt],
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": f'attachment; filename="resume-{item["number"]}.{fmt}"',
            },
        )
