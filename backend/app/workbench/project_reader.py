"""Selected public project evidence. The server must supply a scoped reader explicitly."""

import base64
import json
import re
from threading import Lock
from time import monotonic

import httpx

from app.profiles.store import Conflict


class PublicReader:
    """One approved selection in one process. No token, repository search or ambient credentials."""

    def __init__(self, selected, transport: httpx.BaseTransport):
        if not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}", selected.name
        ):
            raise ValueError("invalid_repository_name")
        if transport is None:
            raise ValueError("explicit_transport_required")
        self._selection = selected.model_copy(deep=True)
        self._transport = transport
        self._lock = Lock()
        self._expires = monotonic() + 300
        self._spent = False

    @property
    def selection(self):
        return self._selection.model_dump()

    def available(self):
        return not self._spent and monotonic() < self._expires

    def __call__(self, name, revision, path, limit):
        with self._lock:
            if (
                not self.available()
                or self.selection != dict(name=name, revision=revision, path=path)
                or limit != 32768
            ):
                raise Conflict("repository_unavailable")
            self._spent = True
        start = monotonic()
        root = "https://api.github.com/repos/" + name

        def read(client, url):
            remaining = 15 - (monotonic() - start)
            if remaining <= 0 or monotonic() >= self._expires:
                raise ValueError
            headers = {"Accept": "application/vnd.github+json", "Accept-Encoding": "identity"}
            client.cookies.clear()
            with client.stream("GET", url, headers=headers, timeout=min(5, remaining)) as response:
                if (
                    response.status_code != 200
                    or response.headers.get("content-encoding", "identity") != "identity"
                ):
                    raise ValueError
                raw = bytearray()
                for part in response.iter_bytes(8192):
                    if (
                        len(raw) + len(part) > 65536
                        or monotonic() - start > 15
                        or monotonic() >= self._expires
                    ):
                        raise ValueError
                    raw.extend(part)
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ValueError
                return data

        try:
            with httpx.Client(
                transport=self._transport, trust_env=False, follow_redirects=False
            ) as client:
                meta = read(client, root)
                if (
                    meta.get("private") is not False
                    or meta.get("visibility") != "public"
                    or meta.get("full_name") != name
                    or type(meta.get("fork")) is not bool
                ):
                    raise ValueError
                file = read(client, root + "/contents/" + path + "?ref=" + revision)
                if (
                    file.get("type") != "file"
                    or file.get("path") != path
                    or file.get("encoding") != "base64"
                    or file.get("html_url") != f"https://github.com/{name}/blob/{revision}/{path}"
                    or not isinstance(file.get("content"), str)
                    or type(file.get("size")) is not int
                ):
                    raise ValueError
                raw = base64.b64decode("".join(file["content"].splitlines()), validate=True)
                if not raw or len(raw) > 24576 or file["size"] != len(raw) or b"\x00" in raw:
                    raise ValueError
                result = json.dumps(
                    dict(**self.selection, fork=meta["fork"], text=raw.decode("utf8")),
                    ensure_ascii=False,
                ).encode()
                if len(result) > limit:
                    raise ValueError
                return result
        except (httpx.HTTPError, ValueError, RecursionError, UnicodeError, OSError):
            raise Conflict("repository_unavailable") from None


class PreparedPreview:
    """One short-lived in-memory snapshot. The browser host never gets a network client."""

    def __init__(self, reader: PublicReader):
        self._until = monotonic() + 300
        self._lock = Lock()
        self._selection = reader.selection
        self._body = reader(**self._selection, limit=32768)

    @property
    def selection(self):
        return self._selection.copy()

    def available(self):
        with self._lock:
            if monotonic() >= self._until:
                self._body = None
            return self._body is not None

    def __call__(self, name, revision, path, limit):
        with self._lock:
            if monotonic() >= self._until:
                self._body = None
            if (
                not self._body
                or self._selection != dict(name=name, revision=revision, path=path)
                or limit != 32768
            ):
                raise Conflict("repository_unavailable")
            body, self._body = self._body, None
            return body
