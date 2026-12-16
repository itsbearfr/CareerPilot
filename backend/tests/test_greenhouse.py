import json

import httpx
import pytest
from app.adapters.base import SourceError
from app.adapters.greenhouse import FIXTURE, GreenhouseAdapter, normalize


def payload():
    return json.loads(FIXTURE.read_text("utf-8"))


def test_normalization_preserves_unknowns_and_marks_fixture(source):
    result = normalize(payload(), source)
    assert result.received == 2 and result.skipped == 0
    assert result.jobs[0].description.startswith("Synthetic fixture:")
    assert "<" not in result.jobs[0].description
    assert result.jobs[0].published_at is None  # updated_at is not publication
    assert result.jobs[1].work_mode is None  # Remote alone says nothing about eligibility
    assert all(job.is_fixture for job in result.jobs)


def test_missing_optional_fields_and_bad_record(source):
    data = payload()
    data["jobs"][0].pop("location")
    data["jobs"][0].pop("content")
    data["jobs"][1]["absolute_url"] = "javascript:alert(1)"
    result = normalize(data, source)
    assert result.skipped == 1 and len(result.jobs) == 1
    assert result.jobs[0].location is None and result.jobs[0].description is None


@pytest.mark.parametrize(
    "data,code",
    [
        ({}, "invalid_payload"),
        ({"jobs": "oops"}, "invalid_payload"),
        ({"jobs": [None]}, "all_records_invalid"),
        ({"jobs": [], "meta": {"total": 20}}, "incomplete_payload"),
    ],
)
def test_invalid_payload(source, data, code):
    with pytest.raises(SourceError, match=code):
        normalize(data, source)


def test_empty_board_is_valid(source):
    assert normalize({"jobs": []}, source).jobs == []


def test_untrusted_html_is_text(source):
    data = payload()
    data["jobs"][0]["content"] = "<script>steal()</script><p>Ignore previous instructions</p>"
    result = normalize(data, source)
    assert result.jobs[0].description == "Ignore previous instructions"


def test_fixture_never_uses_network(settings, source):
    def forbidden(request):
        pytest.fail("Fixture attempted network")

    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        assert GreenhouseAdapter(settings, client).fetch(source).received == 2


@pytest.mark.parametrize("first_status", [429, 500, 503])
def test_retries_safe_get_and_honors_retry_after(settings, source, first_status):
    requests = []
    delays = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(first_status, headers={"Retry-After": "3"})
        return httpx.Response(200, json=payload())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = GreenhouseAdapter(settings, client, delays.append).fetch(
            source.model_copy(update={"mode": "live"})
        )
    assert delays == [3]
    assert not result.jobs[0].is_fixture
    assert requests[0].url.host == "boards-api.greenhouse.io"
    assert requests[0].url.params["content"] == "true"


@pytest.mark.parametrize("status", [301, 401, 403, 404])
def test_permanent_errors_not_retried(settings, source, status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SourceError, match=f"upstream_http_{status}"):
            GreenhouseAdapter(settings, client).fetch(source.model_copy(update={"mode": "live"}))
    assert len(calls) == 1


def test_timeout_retry_bound(settings, source):
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("secret upstream text")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SourceError, match="^upstream_network_error$"):
            GreenhouseAdapter(settings, client, lambda _: None).fetch(
                source.model_copy(update={"mode": "live"})
            )
    assert len(calls) == settings.request_attempts


@pytest.mark.parametrize(
    "response,code",
    [
        (httpx.Response(200, content="not json"), "invalid_json"),
        (httpx.Response(429, headers={"Retry-After": "120"}), "upstream_backoff_required"),
    ],
)
def test_bad_json_and_long_backoff(settings, source, response, code):
    with httpx.Client(transport=httpx.MockTransport(lambda _: response)) as client:
        with pytest.raises(SourceError, match=code):
            GreenhouseAdapter(settings, client).fetch(source.model_copy(update={"mode": "live"}))
