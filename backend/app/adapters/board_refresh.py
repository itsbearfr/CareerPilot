"""One explicit board read. Reuse the standing pinned GET and robots boundary."""

import time
from contextlib import closing
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx

from app.adapters.base import SourceError
from app.adapters.registry import AdapterRegistry
from app.adapters.standing import PublicRun
from app.browser.inspection import InspectionBlocked
from app.workbench.freehire_pilot import ROBOTS, SEARCH


def retry_seconds(header):
    if not header:
        return 60
    try:
        if header.isdigit():
            return int(header)
        return max(1, int((parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds()) + 1)
    except (TypeError, ValueError, OverflowError):
        return 3600


class BoardRead:
    def __init__(self, access, settings, directory, verify, *, started=None):
        self.started = started
        self.attempts = 0
        self.journal = None
        self.access, self.settings, self.directory, self.verify = (
            access,
            settings,
            directory,
            verify,
        )
        self.requests = 0
        self.size = 0
        self.failure = None
        self.retry = 0
        self.elapsed = 0.0

    def clock(self):
        return time.monotonic() + self.elapsed

    def sleep(self, seconds):
        if seconds <= 0:
            return
        if self.clock() + seconds >= self.deadline:
            self.failure = "source_time_budget"
            raise SourceError(self.failure)
        if self.access.transport is None:
            time.sleep(seconds)
        else:
            self.elapsed += seconds

    def recorded(self, url, timeout):
        # Only an in-memory transport can be configured for recorded sources.
        request = httpx.Request("GET", url, headers={"Accept-Encoding": "identity"})
        response = self.access.transport.handle_request(request)
        with closing(response):
            if response.status_code == 429:
                self.retry = retry_seconds(response.headers.get("retry-after"))
            if response.status_code != 200:
                raise SourceError("http_" + str(response.status_code))
            if response.headers.get("content-encoding", "identity") != "identity":
                raise SourceError("encoded_body")
            mime = response.headers.get("content-type", "").split(";")[0]
            if mime != ("text/plain" if url.endswith("/robots.txt") else "application/json"):
                raise SourceError("unsupported_content_type")
            length = response.headers.get("content-length")
            if length is not None and (not length.isdigit() or int(length) > self.limit):
                raise SourceError("response_too_large")
            body = bytearray()
            for part in response.iter_bytes():
                body.extend(part)
                if len(body) > self.limit:
                    raise SourceError("response_too_large")
            return bytes(body), mime

    def fetch(self, source):
        try:
            return self._fetch(source)
        except OSError:
            problem = "journal_review_required" if self.attempts else "journal_unavailable"
            raise SourceError(
                problem,
                dict(
                    journal=self.journal,
                    attempts=self.attempts,
                    requests=self.requests,
                    recorded=bool(self.access.transport),
                ),
            ) from None

    def _fetch(self, source):
        start = self.access.clock() if self.started is None else self.started
        self.deadline = self.clock() + source.max_run_seconds - max(0, self.access.clock() - start)
        root = self.directory.parent.parent
        journal_root = root / "br"
        if (
            self.directory.resolve() != root.resolve() / "board-reads" / self.directory.name
            or journal_root.resolve() != root.resolve() / "br"
            or (self.directory / "access_blocks.json").is_symlink()
        ):
            raise OSError("unsafe_journal_directory")
        self.limit = min(source.max_response_bytes, 2097152)
        # Recorded sources exercise the request-building branch but every durable
        # identity and run remains a fixture. Never substitute a real transport.
        wire = (
            source.model_copy(update={"mode": "live", "live_enabled": True})
            if self.access.transport
            else source
        )
        run = PublicRun(
            self.directory,
            [source],
            authority="recorded_local" if self.access.transport else "explicit_board_read",
            journal_root=journal_root,
            strict_policy=bool(self.access.pilot),
            min_interval=source.min_interval_seconds,
            max_bytes=self.limit,
            fetch=self.recorded if self.access.transport else None,
            clock=self.clock,
            sleep=self.sleep,
        )
        self.journal = run.data["id"]
        if self.access.pilot:
            if run.allowed != {SEARCH} or run.policies != {ROBOTS}:
                raise SourceError("pilot_scope_changed")
            run.data.update(limit=2, per_host_limit=2, operation=self.access.pilot.operation)
        # Test a second atomic replacement before allowing any transport.
        run.save()
        raw = run.fetch

        def bounded(url, timeout):
            self.verify()
            remaining = self.deadline - self.clock()
            if remaining <= 0:
                self.failure = "source_time_budget"
                raise SourceError(self.failure)
            if self.access.pilot:
                if self.attempts >= 2 or url != (ROBOTS, SEARCH)[self.attempts]:
                    self.failure = "request_budget"
                    raise SourceError(self.failure)
                if remaining < source.timeout_seconds:
                    self.failure = "source_time_budget"
                    raise SourceError(self.failure)
            if url in run.allowed:
                if self.requests >= source.max_requests:
                    self.failure = "request_budget"
                    raise SourceError(self.failure)
                self.requests += 1
            try:
                self.attempts += 1
                content, mime = raw(url, min(timeout, source.timeout_seconds, remaining))
                if self.clock() >= self.deadline:
                    raise SourceError("source_time_budget")
                if len(content) > self.limit:
                    raise SourceError("response_too_large")
                self.size += len(content)
                return content, mime
            except (httpx.TimeoutException, TimeoutError) as exc:
                self.failure = "source_timeout"
                raise SourceError(self.failure) from exc
            except (SourceError, InspectionBlocked) as exc:
                self.failure = str(exc)
                self.retry = max(
                    self.retry,
                    retry_seconds(getattr(exc, "retry_after", None))
                    if str(exc) == "http_429"
                    else 0,
                )
                raise

        run.fetch = bounded

        try:
            with httpx.Client(
                transport=httpx.MockTransport(run.handle), trust_env=False, follow_redirects=False
            ) as client:
                registry = AdapterRegistry(self.settings, client)
                if source.adapter in {"lever", "ashby"}:
                    adapter = registry.adapters[source.adapter]
                    adapter.clock, adapter.sleep = self.clock, self.sleep
                batch = registry.fetch(wire)
            if self.clock() > self.deadline:
                raise SourceError("source_time_budget")
            for job in batch.jobs:
                job.is_fixture = source.mode == "fixture"
                if job.source == "greenhouse":
                    if job.description:
                        job.description = " ".join(job.description.split())
                    link = urlsplit(str(job.application_url))
                    if (
                        link.scheme != "https"
                        or link.username is not None
                        or link.password is not None
                        or link.port not in (443, None)
                        or not link.hostname
                    ):
                        raise SourceError("invalid_job_link")
            evidence = batch.evidence
            evidence["attempts"] = self.attempts
            evidence.update(
                journal=run.data["id"],
                requests=self.requests,
                bytes=self.size,
                recorded=bool(self.access.transport),
            )
            return batch
        except (
            SourceError,
            ValueError,
            TypeError,
            OverflowError,
            RecursionError,
            AttributeError,
            httpx.RequestError,
            InspectionBlocked,
        ) as exc:
            code = self.failure or (
                str(exc) if isinstance(exc, SourceError) else "invalid_provider_response"
            )
            evidence = dict(
                getattr(exc, "evidence", {}),
                journal=run.data["id"],
                requests=self.requests,
                bytes=self.size,
                recorded=bool(self.access.transport),
                retrySeconds=self.retry,
                attempts=self.attempts,
            )
            raise SourceError(code, evidence) from None
