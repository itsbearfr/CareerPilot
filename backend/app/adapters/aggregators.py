"""Public personal-use discovery only. Never count aggregator tracking as submission."""

import hashlib
import re
import time
from datetime import UTC, datetime
from urllib.parse import urlencode, urlsplit

from app.adapters.base import FetchResult, SourceError
from app.adapters.public_boards import text
from app.schemas import NormalizedJob


def urls(source):
    if source.adapter == "github_tracker":
        # Data access is blocked separately until the owner supplies written permission.
        return [
            "https://raw.githubusercontent.com/Sarthzk/internship-tracker/main/data/listings.json"
        ]
    params = {
        "q": source.search_query,
        "limit": source.page_size,
        "offset": 0,
        "description_format": "text",
    }
    if source.countries:
        params["countries"] = source.countries
    if source.search_work_mode:
        params["work_mode"] = source.search_work_mode
    return [
        "https://freehire.me/api/v1/agent/jobs/search?"
        + urlencode({**params, "offset": i * source.page_size})
        for i in range(source.max_requests)
    ]


def timestamp(value):
    if not value:
        return None
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("source_timestamp_timezone_missing")
    return d


def normalize(row, source, now):
    slug = row.get("public_slug")
    if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,250}", slug):
        raise ValueError("invalid_aggregator_identifier")
    original = row.get("url") or row.get("source_url")
    if original:
        u = urlsplit(original)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username
            or u.password
            or u.hostname == "freehire.me"
        ):
            original = None
    # FreeHire's /go redirect is robots-disallowed. Never fetch it or substitute it
    # for a verified employer URL. Its record page is only a discovery reference.
    return NormalizedJob(
        source="freehire",
        board=source.board,
        external_id=slug if len(slug) <= 100 else hashlib.sha256(slug.encode()).hexdigest(),
        company=row["company"],
        title=row["title"],
        description=text(row.get("description")),
        location=text(row.get("location")),
        work_mode=row.get("work_mode"),
        published_at=timestamp(row.get("posted_at")),
        application_url=original or "https://freehire.me/jobs/" + slug,
        is_fixture=source.mode == "fixture",
        discovered_at=now,
        source_metadata={
            "aggregator": True,
            "original_employer_verification_required": True,
            "original_application_url": original,
            "original_source": row.get("source"),
            "original_source_id": row.get("external_id"),
            "public_slug": slug,
            "tracking_action_is_submission": False,
            "closed_at": row.get("closed_at"),
            "last_seen_at": row.get("last_seen_at"),
            "updated_at": row.get("updated_at"),
            "employment_type": row.get("employment_type"),
            "compensation": row.get("salary"),
            "countries": row.get("countries", []),
            "provenance": "https://freehire.me/jobs/" + slug,
            "licence": "personal_noncommercial_only",
            "policy_url": "https://freehire.me/terms",
        },
    )


class AggregatorAdapter:
    def __init__(self, settings, client):
        self.client = client

    def fetch(self, source):
        if not source.live_enabled and source.mode == "live":
            raise SourceError("live_source_disabled")
        if source.adapter == "github_tracker":
            # Do not infer a licence from a public repository or a configuration string.
            raise SourceError("github_data_written_permission_required")
        evidence = {
            "coverage": "bounded_search",
            "aggregator": True,
            "records": {},
            "original_verification_required": True,
            "complete_snapshot": False,
            "requests": 0,
            "licence": "personal_noncommercial_only",
        }
        jobs, received, skipped, invalid = [], 0, 0, 0
        began = time.monotonic()
        for url in urls(source):
            if time.monotonic() - began > source.max_run_seconds:
                raise SourceError("aggregator_time_budget", evidence)
            with self.client.stream(
                "GET",
                url,
                timeout=source.timeout_seconds,
                follow_redirects=False,
                headers={"Accept-Encoding": "identity"},
            ) as r:
                evidence["requests"] += 1
                if r.status_code != 200:
                    raise SourceError("aggregator_access_or_transient_failure", evidence)
                body = bytearray()
                for part in r.iter_bytes():
                    body.extend(part)
                    if len(body) > source.max_response_bytes:
                        raise SourceError("aggregator_response_limit", evidence)
                import json

                payload = json.loads(body)
            if (
                not isinstance(payload, dict)
                or not isinstance(payload.get("data"), list)
                or not isinstance(payload.get("meta", {}), dict)
                or payload.get("meta", {}).get("ignored_params")
                or payload.get("ignored_params")
            ):
                raise SourceError("aggregator_schema_or_filter_mismatch", evidence)
            rows = payload["data"]
            if len(rows) > source.page_size:
                raise SourceError("aggregator_page_limit", evidence)
            meta = payload.get("meta", {})
            total = meta.get("total")
            numeric = type(total) is int and 0 <= total <= 9007199254740991
            evidence["reported_total"] = total if numeric else None
            evidence["total_status"] = (
                "unknown"
                if not numeric
                else "inconsistent"
                if total < received + len(rows)
                else "unconfirmed"
                if set(meta) != {"total"}
                else "reported"
            )
            for row in rows:
                received += 1
                try:
                    if not isinstance(row, dict):
                        raise ValueError("invalid_record")
                    job = normalize(row, source, datetime.now(UTC))
                    evidence["records"][job.external_id] = job.source_metadata
                    if row.get("closed_at"):
                        if timestamp(row["closed_at"]) <= job.discovered_at:
                            evidence.setdefault("closed_ids", []).append(job.external_id)
                        skipped += 1
                    else:
                        jobs.append(job)
                except (ValueError, TypeError, KeyError, AttributeError):
                    invalid += 1
                    skipped += 1
            if len(rows) < source.page_size:
                break
        if received and invalid == received:
            raise SourceError("all_records_invalid", evidence)
        return FetchResult(jobs, received, skipped, evidence)
