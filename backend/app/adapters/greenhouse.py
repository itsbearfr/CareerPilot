import json
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import httpx
from pydantic import AwareDatetime, BaseModel, Field, HttpUrl, ValidationError

from app.adapters.base import FetchResult, SourceError
from app.core.config import Settings, SourceConfig
from app.schemas import NormalizedJob

FIXTURE = Path(__file__).parents[2] / "fixtures" / "greenhouse.json"
MAX_BYTES = 10_000_000


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


class Location(BaseModel):
    name: str | None = None


class RawJob(BaseModel):
    id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=1, max_length=500)
    content: str | None = None
    location: Location | None = None
    absolute_url: HttpUrl
    first_published: AwareDatetime | None = None
    application_deadline: AwareDatetime | None = None


def normalize(payload: object, source: SourceConfig) -> FetchResult:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise SourceError("invalid_payload")
    # List jobs is an unpaginated endpoint. Reject apparent truncation instead of
    # silently recording an incomplete board as a successful full fetch.
    raw_jobs = payload["jobs"]
    total = payload.get("meta", {}).get("total") if isinstance(payload.get("meta"), dict) else None
    meta = payload.get("meta")
    exact = (
        type(total) is int
        and total >= 0
        and isinstance(meta, dict)
        and set(meta) == {"total"}
        and set(payload) == {"jobs", "meta"}
    )
    if exact and total != len(raw_jobs):
        raise SourceError("incomplete_payload")
    jobs = []
    skipped = 0
    now = datetime.now(UTC)
    for item in raw_jobs:
        try:
            raw = RawJob.model_validate(item)
            parser = PlainText()
            if raw.content:
                parser.feed(unescape(raw.content))
            jobs.append(
                NormalizedJob(
                    board=source.board,
                    external_id=str(raw.id),
                    company=source.company,
                    title=raw.title,
                    description=" ".join(parser.parts).strip() or None,
                    location=raw.location.name if raw.location else None,
                    application_url=raw.absolute_url,
                    is_fixture=source.mode == "fixture",
                    discovered_at=now,
                    published_at=raw.first_published,
                    application_deadline=raw.application_deadline,
                )
            )
        except ValidationError:
            skipped += 1
    if raw_jobs and not jobs:
        raise SourceError("all_records_invalid")
    return FetchResult(
        jobs=jobs,
        received=len(raw_jobs),
        skipped=skipped,
        evidence={
            "coverage": "incomplete" if skipped else "complete" if exact else "unknown",
            "reported_total": total if exact else None,
            "total_status": "exact" if exact else "unconfirmed",
        },
    )


class GreenhouseAdapter:
    def __init__(self, settings: Settings, client: httpx.Client, sleep=time.sleep):
        self.settings = settings
        self.client = client
        self.sleep = sleep

    def fetch(self, source: SourceConfig) -> FetchResult:
        if source.mode == "fixture":
            return normalize(json.loads(FIXTURE.read_text("utf-8")), source)
        url = f"https://boards-api.greenhouse.io/v1/boards/{source.board}/jobs"
        for attempt in range(self.settings.request_attempts):
            delay = max(self.settings.request_min_interval_seconds, 2**attempt)
            try:
                with self.client.stream("GET", url, params={"content": "true"}) as response:
                    if response.status_code == 429 or response.status_code >= 500:
                        retry_after = response.headers.get("retry-after")
                        if retry_after:
                            try:
                                delay = max(delay, float(retry_after))
                            except ValueError:
                                try:
                                    delay = max(
                                        delay,
                                        (
                                            parsedate_to_datetime(retry_after) - datetime.now(UTC)
                                        ).total_seconds(),
                                    )
                                except (ValueError, TypeError):
                                    raise SourceError("invalid_retry_after") from None
                        # Never retry sooner than the server permits. Long waits
                        # are left to a later scheduled run.
                        if delay > 30:
                            raise SourceError("upstream_backoff_required")
                        error = "upstream_temporarily_unavailable"
                    elif response.status_code != 200:
                        raise SourceError(f"upstream_http_{response.status_code}")
                    else:
                        body = bytearray()
                        for chunk in response.iter_bytes():
                            body.extend(chunk)
                            if len(body) > MAX_BYTES:
                                raise SourceError("response_too_large")
                        try:
                            return normalize(json.loads(body), source)
                        except (ValueError, UnicodeError):
                            raise SourceError("invalid_json") from None
            except httpx.RequestError:
                error = "upstream_network_error"
            if attempt + 1 < self.settings.request_attempts:
                self.sleep(delay)
        raise SourceError(error)
