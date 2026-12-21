"""Bounded public GET adapters. Provider methods never implement application endpoints."""

import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx

from app.adapters.base import FetchResult, SourceError
from app.adapters.greenhouse import PlainText
from app.schemas import NormalizedJob

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
DENIED_ASHBY = {"aistudio", "certifyos", "meraki-labs", "outmarket"}


def text(value):
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 100_000:
        raise ValueError("invalid_text")
    parser = PlainText()
    parser.feed(value)
    return " ".join(" ".join(parser.parts).split())[:20_000] or None


def canonical(value, host, board, identifier=None, *, apply=False):
    if not isinstance(value, str):
        raise ValueError("invalid_job_url")
    url = urlsplit(value)
    parts = url.path.strip("/").split("/")
    if (
        url.scheme != "https"
        or url.netloc != host
        or url.fragment
        or len(parts) not in ({2, 3} if apply else {2})
        or parts[0] != board
        or (len(parts) == 3 and parts[2] != "application" and parts[2] != "apply")
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", parts[1])
        or (identifier is not None and parts[1] != identifier)
        or any(
            not (k.startswith("utm_") or k in {"source", "lever-source", "embed"})
            for k, _ in parse_qsl(url.query)
        )
    ):
        raise ValueError("invalid_job_url")
    return "https://" + host + "/" + "/".join(parts), parts[1]


def compensation(raw):
    if raw is None:
        return None
    if not isinstance(raw, dict) or len(json.dumps(raw)) > 20_000:
        raise ValueError("invalid_compensation")
    components = raw.get("summaryComponents", [raw])
    if not isinstance(components, list) or len(components) > 20:
        raise ValueError("invalid_compensation")
    output = []
    for component in components:
        if not isinstance(component, dict):
            raise ValueError("invalid_compensation")
        row = {
            "currency": component.get("currency", component.get("currencyCode")),
            "interval": component.get("interval"),
            "min": component.get("min", component.get("minValue")),
            "max": component.get("max", component.get("maxValue")),
        }
        for key in ("min", "max"):
            if row[key] is not None and (
                type(row[key]) not in {int, float} or not 0 <= row[key] < 1e12
            ):
                raise ValueError("invalid_compensation_amount")
        if row["min"] is not None and row["max"] is not None and row["min"] > row["max"]:
            raise ValueError("invalid_compensation_range")
        for key in ("currency", "interval"):
            if row[key] is not None and (not isinstance(row[key], str) or len(row[key]) > 100):
                raise ValueError("invalid_compensation_unit")
        row["kind"] = text(component.get("compensationType"))
        output.append(row)
    return {
        "components": output,
        "summary": text(
            raw.get("compensationTierSummary") or raw.get("scrapeableCompensationSalarySummary")
        ),
    }


def excluded_id(item, source, evidence, reason):
    # Require the configured board and a validated provider reference, even
    # though these records never enter the ordinary normalization pipeline.
    try:
        if source.adapter == "ashby":
            _, identifier = canonical(item.get("jobUrl"), "jobs.ashbyhq.com", source.board)
        else:
            host = "jobs.eu.lever.co" if source.region == "eu" else "jobs.lever.co"
            _, identifier = canonical(item.get("hostedUrl"), host, source.board)
            if identifier != item.get("id"):
                return
        evidence.setdefault(reason, []).append(identifier)
    except ValueError:
        return


def normalize_item(item, source, now):
    if not isinstance(item, dict):
        raise ValueError("invalid_record")
    if source.adapter == "lever":
        identifier = item.get("id")
        if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", identifier):
            raise ValueError("invalid_id")
        host = "jobs.eu.lever.co" if source.region == "eu" else "jobs.lever.co"
        hosted, _ = canonical(item.get("hostedUrl"), host, source.board, identifier)
        application, _ = canonical(
            item.get("applyUrl") or hosted, host, source.board, identifier, apply=True
        )
        categories = item.get("categories", {})
        if not isinstance(categories, dict):
            raise ValueError("invalid_categories")
        title, location = item.get("text"), text(categories.get("location"))
        locations = categories.get("allLocations") or ([location] if location else [])
        employment = text(categories.get("commitment"))
        description_parts = [item.get("descriptionPlain") or item.get("description")]
        lists = item.get("lists", [])
        if not isinstance(lists, list) or len(lists) > 50:
            raise ValueError("invalid_description_lists")
        for entry in lists:
            if not isinstance(entry, dict):
                raise ValueError("invalid_description_list")
            description_parts.extend([entry.get("text"), entry.get("content")])
        description_parts.append(item.get("additionalPlain") or item.get("additional"))
        description = "\n".join(filter(None, (text(v) for v in description_parts))) or None
        workplace = item.get("workplaceType")
        pay = compensation(item.get("salaryRange"))
        salary_text = text(item.get("salaryDescriptionPlain") or item.get("salaryDescription"))
        if salary_text:
            pay = pay or {"components": []}
            pay["summary"] = salary_text
        published = None  # Public posting schema does not guarantee a publication timestamp.
    else:
        hosted, identifier = canonical(item.get("jobUrl"), "jobs.ashbyhq.com", source.board)
        application, _ = canonical(
            item.get("applyUrl") or hosted, "jobs.ashbyhq.com", source.board, identifier, apply=True
        )
        title, location = item.get("title"), text(item.get("location"))
        secondary = item.get("secondaryLocations", [])
        if not isinstance(secondary, list) or len(secondary) > 100:
            raise ValueError("invalid_locations")
        locations = ([location] if location else []) + [text(v.get("location")) for v in secondary]
        employment = text(item.get("employmentType"))
        description = text(item.get("descriptionPlain") or item.get("descriptionHtml"))
        workplace = item.get("workplaceType")
        pay = compensation(item.get("compensation"))
        published = item.get("publishedAt")
        if published is not None:
            published = datetime.fromisoformat(published.replace("Z", "+00:00"))
            if published.tzinfo is None:
                raise ValueError("naive_publication_date")
            published = published.astimezone(UTC)
    if not isinstance(title, str) or not title.strip():
        raise ValueError("invalid_title")
    if not isinstance(locations, list) or len(locations) > 100:
        raise ValueError("invalid_locations")
    locations = list(dict.fromkeys(filter(None, (text(v) for v in locations))))
    mode = workplace.lower() if isinstance(workplace, str) else None
    if mode == "onsite":
        mode = "on-site"
    if mode not in {"remote", "hybrid", "on-site"}:
        mode = None
    return NormalizedJob(
        source=source.adapter,
        board=("eu:" if source.region == "eu" else "") + source.board,
        external_id=identifier,
        company=source.company,
        title=text(title),
        description=description,
        location=location,
        work_mode=mode,
        published_at=published,
        application_url=application,
        is_fixture=source.mode == "fixture",
        discovered_at=now,
        source_metadata={
            "hosted_url": hosted,
            "locations": locations,
            "employment_type": employment,
            "compensation": pay,
            "remote_eligibility": None,
            "provider_region": source.region,
            "provider_is_remote": item.get("isRemote")
            if type(item.get("isRemote")) is bool
            else None,
            "observed_at": now.isoformat(),
            "publication_date_inferred": False,
        },
    )


class PublicBoardAdapter:
    provider = ""

    def __init__(self, settings, client, *, sleep=time.sleep, clock=time.monotonic):
        self.settings, self.client, self.sleep, self.clock = settings, client, sleep, clock

    def fetch(self, source):
        evidence = {
            "provider": source.adapter,
            "region": source.region,
            "observed_at": datetime.now(UTC).isoformat(),
            "requests": 0,
            "bytes": 0,
            "coverage": "unknown",
            "exclusions": [],
            "records": {},
        }
        if source.adapter != self.provider:
            raise SourceError("adapter_source_mismatch")
        if source.mode == "live" and not source.live_enabled:
            raise SourceError("live_source_disabled", evidence)
        if (
            source.mode == "live"
            and source.adapter == "ashby"
            and source.board.lower() in DENIED_ASHBY
        ):
            raise SourceError("previously_denied_source", evidence)
        started, last, payloads, complete = self.clock(), None, [], False

        def fail(code):
            evidence["coverage"] = "incomplete" if payloads else "unknown"
            raise SourceError(code, evidence)

        for page in range(source.max_requests):
            if source.mode == "fixture":
                payload = json.loads((FIXTURES / (self.provider + ".json")).read_text("utf-8"))
            else:
                delay = max(
                    0,
                    (last if last is not None else -100000)
                    + source.min_interval_seconds
                    - self.clock(),
                )
                if self.clock() - started + delay >= source.max_run_seconds:
                    fail("source_time_budget")
                if delay:
                    self.sleep(delay)
                if self.clock() - started >= source.max_run_seconds:
                    fail("source_time_budget")
                if self.provider == "lever":
                    host = "api.eu.lever.co" if source.region == "eu" else "api.lever.co"
                    url = f"https://{host}/v0/postings/{source.board}"
                    params = {
                        "mode": "json",
                        "skip": page * source.page_size,
                        "limit": source.page_size,
                    }
                else:
                    url = f"https://api.ashbyhq.com/posting-api/job-board/{source.board}"
                    params = {"includeCompensation": "true"}
                evidence["requests"] += 1
                last = self.clock()
                try:
                    with self.client.stream(
                        "GET",
                        url,
                        params=params,
                        follow_redirects=False,
                        auth=None,
                        timeout=min(
                            source.timeout_seconds, source.max_run_seconds - (last - started)
                        ),
                        headers={
                            "Accept": "application/json",
                            "Accept-Encoding": "identity",
                            "Cookie": "",
                            "Authorization": "",
                        },
                    ) as response:
                        status = response.status_code
                        if status != 200:
                            evidence["http_status"] = status
                            evidence["retry_after"] = response.headers.get("retry-after", "")[:100]
                            codes = {
                                401: "source_access_denied",
                                403: "source_access_denied",
                                404: "board_unavailable",
                                410: "board_unavailable",
                                429: "source_rate_limited",
                            }
                            # No immediate retries; Retry-After never shortened. A later run needs
                            # a new approved source budget; no sleep/retry loop around denied reads.
                            fail(
                                codes.get(
                                    status,
                                    "source_transient_failure"
                                    if status >= 500
                                    else "source_redirect_or_http_error",
                                )
                            )
                        if response.headers.get("content-encoding", "identity") != "identity":
                            fail("compressed_response_not_supported")
                        content_type = response.headers.get("content-type", "").split(";")[0]
                        if content_type not in {"application/json", ""}:
                            fail("invalid_json_content_type")
                        length = response.headers.get("content-length")
                        if length is not None and (
                            not length.isdigit() or int(length) > source.max_response_bytes
                        ):
                            fail("response_too_large")
                        body = bytearray()
                        for chunk in response.iter_bytes():
                            body.extend(chunk)
                            evidence["bytes"] += len(chunk)
                            if len(body) > source.max_response_bytes:
                                fail("response_too_large")
                            if self.clock() - started >= source.max_run_seconds:
                                fail("source_time_budget")
                        payload = json.loads(body)
                except httpx.RequestError:
                    fail("source_network_failure")
                except (ValueError, UnicodeError):
                    fail("invalid_json")
            rows = (
                payload
                if self.provider == "lever"
                else payload.get("jobs")
                if isinstance(payload, dict)
                else None
            )
            if not isinstance(rows, list) or len(rows) > (
                source.page_size if self.provider == "lever" else 2000
            ):
                fail("invalid_or_oversized_payload")
            payloads.extend(rows)
            if source.mode == "fixture" or self.provider == "ashby" or len(rows) < source.page_size:
                complete = True
                break
        jobs, seen, skipped = [], set(), 0
        now = datetime.now(UTC)
        for item in payloads:
            if isinstance(item, dict) and item.get("state") in {"closed", "archived"}:
                skipped += 1
                excluded_id(item, source, evidence, "closed_ids")
                evidence["exclusions"].append("explicit_closed_record")
                continue
            if (
                self.provider == "ashby"
                and isinstance(item, dict)
                and item.get("isListed") is not True
            ):
                skipped += 1
                excluded_id(item, source, evidence, "unlisted_ids")
                evidence["exclusions"].append("unlisted_or_listing_state_unknown")
                continue
            try:
                job = normalize_item(item, source, now)
                if job.external_id in seen:
                    complete = False
                    skipped += 1
                    evidence["exclusions"].append("duplicate_provider_id")
                    continue
                seen.add(job.external_id)
                jobs.append(job)
                evidence["records"][job.external_id] = job.source_metadata
            except (ValueError, TypeError, AttributeError):
                skipped += 1
                complete = False
                evidence["exclusions"].append("invalid_record")
        if payloads and not jobs and "invalid_record" in evidence["exclusions"]:
            fail("all_records_invalid")
        evidence["coverage"] = "complete" if complete else "incomplete"
        evidence["closure_inferred_from_absence"] = False
        return FetchResult(jobs, len(payloads), skipped, evidence)
