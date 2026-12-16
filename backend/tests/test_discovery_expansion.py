import copy
import json
from datetime import UTC, datetime
from unittest.mock import Mock

import httpx
import pytest
from app.adapters.ashby import AshbyAdapter
from app.adapters.base import SourceError
from app.adapters.lever import LeverAdapter
from app.adapters.public_boards import FIXTURES, canonical, normalize_item
from app.adapters.registry import AdapterRegistry
from app.core.config import SourceConfig
from pydantic import ValidationError


def source(provider="lever", **kwargs):
    return SourceConfig(
        id="test-" + provider, adapter=provider, board="synthetic", company="Synthetic Co", **kwargs
    )


def payload(provider="lever"):
    return json.loads((FIXTURES / (provider + ".json")).read_text("utf-8"))


def run(settings, provider="lever", response=None, **kwargs):
    calls = []

    def handler(request):
        calls.append(request)
        return response(request) if callable(response) else httpx.Response(200, json=response)

    with httpx.Client(transport=httpx.MockTransport(handler), trust_env=False) as client:
        adapter = {"lever": LeverAdapter, "ashby": AshbyAdapter}[provider](
            settings, client, sleep=lambda _: None
        )
        result = adapter.fetch(
            source(
                provider,
                mode="live",
                live_enabled=True,
                provenance="synthetic transport only",
                **kwargs,
            )
        )
    return result, calls


@pytest.mark.parametrize("provider", ["lever", "ashby"])
def test_fixture_registry_never_network(settings, provider):
    transport = Mock(side_effect=AssertionError("network forbidden"))
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        result = AdapterRegistry(settings, client).fetch(source(provider))
    assert result.received == 1 and result.jobs[0].is_fixture
    assert result.evidence["requests"] == 0 and result.evidence["coverage"] == "complete"
    transport.assert_not_called()


@pytest.mark.parametrize("provider", ["lever", "ashby"])
def test_live_sources_default_disabled(settings, provider):
    with httpx.Client(transport=httpx.MockTransport(Mock(side_effect=AssertionError))) as client:
        with pytest.raises(SourceError, match="live_source_disabled"):
            AdapterRegistry(settings, client).fetch(source(provider, mode="live"))


@pytest.mark.parametrize("board", ["aistudio", "certifyos", "Meraki-Labs", "outmarket"])
def test_denied_ashby_sources_never_retried(settings, board):
    with httpx.Client(transport=httpx.MockTransport(Mock(side_effect=AssertionError))) as client:
        with pytest.raises(SourceError, match="previously_denied_source"):
            AshbyAdapter(settings, client).fetch(
                SourceConfig(
                    id="deny",
                    adapter="ashby",
                    board=board,
                    company="Blocked",
                    mode="live",
                    live_enabled=True,
                    provenance="not permission to retry denied source",
                )
            )


@pytest.mark.parametrize("region,host", [("global", "api.lever.co"), ("eu", "api.eu.lever.co")])
def test_lever_region_endpoints_and_normalization(settings, region, host):
    data = payload()
    if region == "eu":
        for k in ("hostedUrl", "applyUrl"):
            data[0][k] = data[0][k].replace("jobs.lever.co", "jobs.eu.lever.co")
    result, calls = run(settings, response=data, region=region)
    assert calls[0].url.host == host and calls[0].method == "GET"
    assert calls[0].url.params["mode"] == "json"
    assert calls[0].extensions["timeout"]["read"] <= 10
    job = result.jobs[0]
    assert job.published_at is None and job.work_mode == "remote"
    assert job.source_metadata["locations"] == ["India", "Jaipur"]
    assert job.source_metadata["employment_type"] == "Intern"
    assert job.source_metadata["compensation"]["components"][0]["currency"] == "INR"
    assert job.board == ("eu:synthetic" if region == "eu" else "synthetic")


def test_ashby_publication_pay_and_untrusted_html(settings):
    result, calls = run(settings, "ashby", payload("ashby"))
    job = result.jobs[0]
    assert calls[0].url.path == "/posting-api/job-board/synthetic"
    assert calls[0].url.params["includeCompensation"] == "true"
    assert job.published_at == datetime(2026, 12, 1, 3, 30, tzinfo=UTC)
    assert "untrusted" not in job.description
    assert job.source_metadata["compensation"]["components"][0]["min"] == 15000
    assert job.source_metadata["remote_eligibility"] is None


@pytest.mark.parametrize(
    "status,code",
    [
        (401, "access_denied"),
        (403, "access_denied"),
        (404, "board_unavailable"),
        (410, "board_unavailable"),
        (429, "rate_limited"),
        (500, "transient_failure"),
        (503, "transient_failure"),
        (302, "redirect_or_http_error"),
    ],
)
def test_failure_classification_no_retry(settings, status, code):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            status, headers={"retry-after": "120", "location": "https://evil.invalid"}
        )

    with pytest.raises(SourceError, match=code) as e:
        run(settings, response=handler)
    assert len(calls) == 1 and e.value.evidence["coverage"] == "unknown"
    assert e.value.evidence["retry_after"] == "120"


def test_bounded_pagination_complete_partial_and_duplicate(settings):
    first = payload()

    def pages(request):
        return httpx.Response(200, json=first if request.url.params["skip"] == "0" else [])

    complete, calls = run(settings, response=pages, page_size=1)
    assert len(calls) == 2 and complete.evidence["coverage"] == "complete"
    partial, calls = run(settings, response=first, page_size=1, max_requests=1)
    assert len(calls) == 1 and partial.evidence["coverage"] == "incomplete"
    loop, calls = run(settings, response=first, page_size=1, max_requests=2)
    assert len(calls) == 2 and len(loop.jobs) == 1 and loop.skipped == 1
    assert loop.evidence["coverage"] == "incomplete"


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", None),
        ("publishedAt", "2026-12-01T00:00:00"),
        ("jobUrl", "https://evil.invalid/synthetic/x"),
        ("compensation", {"min": -3}),
        ("secondaryLocations", [None]),
    ],
)
def test_malformed_ashby_record_fails_closed(settings, field, value):
    data = payload("ashby")
    data["jobs"][0][field] = value
    with pytest.raises(SourceError, match="all_records_invalid"):
        run(settings, "ashby", data)


def test_unlisted_closed_missing_pay_and_invalid_record_coverage(settings):
    data = payload("ashby")
    valid = copy.deepcopy(data["jobs"][0])
    valid.pop("compensation")
    unlisted = copy.deepcopy(valid)
    unlisted["isListed"] = False
    closed = copy.deepcopy(valid)
    closed["state"] = "closed"
    data["jobs"] = [valid, unlisted, closed, None]
    result, _ = run(settings, "ashby", data)
    assert len(result.jobs) == 1 and result.skipped == 3
    assert result.jobs[0].source_metadata["compensation"] is None
    assert not result.evidence["closure_inferred_from_absence"]
    assert result.evidence["coverage"] == "incomplete"


@pytest.mark.parametrize(
    "url",
    [
        "http://jobs.lever.co/synthetic/a",
        "https://jobs.lever.co.evil.invalid/synthetic/a",
        "https://u@jobs.lever.co/synthetic/a",
        "https://jobs.lever.co/synthetic/a?redirect=evil",
        "https://jobs.lever.co/other/a",
        "https://jobs.lever.co/synthetic/a#token",
    ],
)
def test_canonical_link_rejects_untrusted_targets(url):
    with pytest.raises(ValueError):
        canonical(url, "jobs.lever.co", "synthetic")


@pytest.mark.parametrize(
    "bad",
    [
        {"board": "../evil"},
        {"region": "us"},
        {"max_requests": 6},
        {"live_enabled": True},
        {"url": "https://evil.invalid"},
    ],
)
def test_invalid_source_config(bad):
    values = {"id": "x", "adapter": "lever", "board": "synthetic", "company": "Synthetic"}
    values.update(bad)
    with pytest.raises(ValidationError):
        SourceConfig(**values)


def test_body_and_json_limits(settings):
    for response, code in [
        (httpx.Response(200, content=b"x" * 2048), "response_too_large"),
        (httpx.Response(200, content=b"{bad"), "invalid_json"),
        (httpx.Response(200, json={}), "invalid_or_oversized_payload"),
    ]:
        with pytest.raises(SourceError, match=code):
            run(settings, response=lambda _, response=response: response, max_response_bytes=1024)


def test_network_failure_and_partial_snapshot_error(settings):
    def failure(request):
        raise httpx.ReadTimeout("synthetic", request=request)

    with pytest.raises(SourceError, match="network_failure"):
        run(settings, response=failure)

    def partial(request):
        return (
            httpx.Response(200, json=payload())
            if request.url.params["skip"] == "0"
            else httpx.Response(503)
        )

    with pytest.raises(SourceError) as error:
        run(settings, response=partial, page_size=1)
    assert error.value.evidence["coverage"] == "incomplete"


def test_no_work_mode_or_date_inferred_from_location():
    item = payload()[0]
    item.pop("workplaceType")
    item["categories"]["location"] = "Remote India"
    job = normalize_item(item, source(), datetime.now(UTC))
    assert job.work_mode is None and job.published_at is None


def test_ashby_onsite_and_compensation_text_fallback():
    item = payload("ashby")["jobs"][0]
    item["workplaceType"] = "OnSite"
    item["compensation"] = {"scrapeableCompensationSalarySummary": "INR monthly stipend"}
    job = normalize_item(item, source("ashby"), datetime.now(UTC))
    assert job.work_mode == "on-site"
    assert job.source_metadata["compensation"]["summary"] == "INR monthly stipend"


def test_source_request_rate_and_total_deadline(settings):
    now = [0.0]
    delays = []

    def sleep(delay):
        delays.append(delay)
        now[0] += delay

    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload()))
    ) as client:
        adapter = LeverAdapter(settings, client, sleep=sleep, clock=lambda: now[0])
        adapter.fetch(
            source(
                mode="live", live_enabled=True, provenance="fixture", page_size=1, max_requests=2
            )
        )
        assert delays == [1]
        with pytest.raises(SourceError, match="time_budget"):
            adapter.fetch(
                source(
                    mode="live",
                    live_enabled=True,
                    provenance="fixture",
                    page_size=1,
                    max_run_seconds=0.5,
                )
            )
