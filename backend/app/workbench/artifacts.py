"""Opt-in contracts. Callers supply a scoped client, never a URL or credentials."""

import hashlib
import re

from app.workbench.planner import fingerprint


def repository_proposal(slug, read_public):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,99}", slug):
        raise ValueError("repository_reference")
    record = read_public(slug)
    if record.get("full_name") != slug or record.get("private") is not False:
        raise ValueError("repository_unavailable")
    return dict(
        reference="https://github.com/" + slug,
        description=str(record.get("description") or "")[:1000],
        status="proposed",
        personal_claims=[],
        evidence=fingerprint(record),
    )


class PrivateObjects:
    def __init__(self, client, bucket, scope):
        if not scope or not bucket:
            raise ValueError("missing_scope")
        self.client, self.bucket, self.prefix = client, bucket, fingerprint(scope) + "/"

    def store(self, raw):
        if len(raw) > 5000000:
            raise ValueError("size")
        digest = hashlib.sha256(raw).hexdigest()
        self.client.put_object(
            Bucket=self.bucket,
            Key=self.prefix + digest,
            Body=raw,
            ServerSideEncryption="AES256",
            IfNoneMatch="*",
        )
        return digest

    def read(self, digest):
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("digest")
        response = self.client.get_object(Bucket=self.bucket, Key=self.prefix + digest)
        with response["Body"] as stream:
            raw = stream.read(5000001)
        if len(raw) > 5000000 or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("integrity")
        return raw
