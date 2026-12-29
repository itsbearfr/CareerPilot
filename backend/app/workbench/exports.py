"""Atomic, private artifact publication. Only reviewed PDFs join the existing registry."""

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Response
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
            and self.owner
            and self.bucket
            and self.now() < self.expires
            and self.authorize() == self.owner,
            "object_access_denied",
        )
        require(
            type(entry.get("size")) is int
            and 0 < entry["size"] <= 5000000
            and isinstance(entry.get("sha256"), str)
            and len(entry["sha256"]) == 64
            and all(ch in "0123456789abcdef" for ch in entry["sha256"]),
            "invalid_object_manifest",
        )
        return "private/" + fingerprint([self.owner, entry["sha256"]])

    def put(self, entry, raw):
        key = self.key(entry)
        require(sha(raw) == entry["sha256"] and len(raw) == entry["size"])
        result = self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=raw,
            ACL="private",
            ServerSideEncryption="AES256",
            IfNoneMatch="*",
            Expires=self.expires,
        )
        self.key(entry)
        return result

    def get(self, entry, *, version=None):
        args = dict(Bucket=self.bucket, Key=self.key(entry))
        if version is not None:
            require(
                isinstance(version, str) and 0 < len(version) <= 1024 and version != "null",
                "unversioned_object",
            )
            args["VersionId"] = version
        obj = self.client.get_object(**args)
        try:
            require(version is None or obj.get("VersionId") == version, "private_object_changed")
            raw = obj["Body"].read(entry["size"] + 1)
        finally:
            obj["Body"].close()
        self.key(entry)
        require(len(raw) == entry["size"] and sha(raw) == entry["sha256"], "private_object_changed")
        return raw

    def _journal(self, root, entry):
        # The trusted host supplies one private export directory for each workspace.
        # Bind all formats of the same content to the same remote key.
        uid = fingerprint([self.bucket, self.key(entry)])
        path = Path(root).resolve() / (".transfer-" + uid)
        require(not path.is_symlink() and path.resolve() == path, "private_object_held")
        return path

    def _claim(self, path):
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            raise HTTPException(409, "private_object_held") from None

    def _record(self, path, record):
        # Single writer after an exclusive directory claim. A torn receipt stays held.
        with path.open("xb") as stream:
            stream.write(json.dumps(dict(record=record, checksum=fingerprint(record))).encode())
            stream.flush()
            os.fsync(stream.fileno())

    def receipt(self, root, entry, fmt):
        key = self.key(entry)
        journal = self._journal(root, entry)
        path = journal / "verified"
        try:
            require(not (journal / "removal").exists() and not (journal / "removal").is_symlink())
            require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 32768)
            data = json.loads(path.read_bytes())
            record = data["record"]
            require(data["checksum"] == fingerprint(record))
            require(
                record["bucket"] == self.bucket and record["key"] == key and record["format"] == fmt
            )
            version = record["version"]
            require(isinstance(version, str) and 0 < len(version) <= 1024 and version != "null")
        except (OSError, KeyError, TypeError, ValueError, HTTPException):
            raise HTTPException(409, "private_copy_not_verified") from None
        self.key(entry)
        return record

    def backup(self, root, entry, fmt):
        """A fresh claim is required even across process restarts and lost acknowledgements."""
        key = self.key(entry)
        require(fmt in MIME)
        raw = read(root, entry, fmt)
        journal = self._journal(root, entry)
        self._claim(journal)
        try:
            response = self.put(entry, raw)
            version = response["VersionId"]
            require(version is not None and self.get(entry, version=version) == raw)
            receipt = dict(bucket=self.bucket, key=key, version=version, format=fmt)
            self._record(journal / "verified", receipt)
            self.key(entry)
            return receipt
        except Exception:
            raise HTTPException(409, "private_object_outcome_unknown") from None

    def remove_copy(self, root, entry, fmt, receipt):
        """One attempt for the verified remote version only. Never delete a local export."""
        key = self.key(entry)
        require(type(receipt) is dict and fmt in MIME, "private_copy_not_verified")
        saved = self.receipt(root, entry, fmt)
        require(saved == receipt, "private_copy_not_verified")
        version = saved["version"]
        require(
            read(root, entry, fmt) == self.get(entry, version=version), "private_object_changed"
        )
        path = self._journal(root, entry) / "removal"
        self._claim(path)
        try:
            self.key(entry)
            result = self.client.delete_object(Bucket=self.bucket, Key=key, VersionId=version)
            require(result.get("VersionId") == version and not result.get("DeleteMarker"))
            self.key(entry)
            self._record(path / "confirmed", saved)
        except Exception:
            raise HTTPException(409, "private_object_outcome_unknown") from None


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
