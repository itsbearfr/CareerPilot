import json
from unittest.mock import Mock

import pytest
from app.adapters import controlled_verification as v
from app.adapters.base import SourceError


def budget(tmp_path, kind="api"):
    now = [0.0]
    b = v.ReadBudget(
        kind,
        tmp_path / (kind + ".json"),
        clock=lambda: now[0],
        sleep=lambda s: now.__setitem__(0, now[0] + s),
    )
    return b, now


@pytest.mark.parametrize(
    "kind,url",
    [
        ("api", v.INVENTORY[0]),
        ("inventory", v.API[0]),
        ("api", v.API[0] + "&extra=1"),
        ("inventory", v.INVENTORY[1] + "/apply"),
    ],
)
def test_no_cross_budget_or_allowlist_expansion(tmp_path, kind, url):
    b, _ = budget(tmp_path, kind)
    transport = Mock()
    with pytest.raises(SourceError, match="outside_proposal_allowlist"):
        b.get(url, transport)
    transport.assert_not_called()


def test_get_intent_durable_and_replay_refused(tmp_path):
    b, _ = budget(tmp_path)

    def fail(*a):
        assert json.loads(b.path.read_text())["requests"][0]["status"] == "intent"
        raise OSError("synthetic")

    with pytest.raises(OSError):
        b.get(v.API[0], fail)
    with pytest.raises(SourceError, match="duplicate_request"):
        b.get(v.API[0], Mock())
    with pytest.raises(FileExistsError):
        budget(tmp_path)


def test_conditional_pagination_and_request_budget(tmp_path):
    b, now = budget(tmp_path)
    transport = Mock(return_value=(200, b"[]", "application/json"))
    with pytest.raises(SourceError, match="pagination_not_authorized"):
        b.get(v.API[1], transport)
    b.get(v.API[0], transport)
    b.completed_page_sizes[v.API[0]] = 100
    b.get(v.API[1], transport)
    assert now[0] == 2
    b.completed_page_sizes[v.API[1]] = 100
    b.get(v.API[2], transport)
    b.get(v.API[3], transport)
    with pytest.raises(SourceError, match="proposal_request_budget"):
        b.get(v.API[3], transport)


@pytest.mark.parametrize("status", [301, 401, 403, 404, 429, 500])
def test_transport_non200_never_follows_redirect_or_reads_body(monkeypatch, status):
    connection = Mock(sock=None)
    response = Mock(status=status)
    connection.getresponse.return_value = response
    monkeypatch.setattr(v, "public_addresses", lambda *a: ["8.8.8.8"])
    monkeypatch.setattr(v, "PinnedHTTPS", lambda *a: connection)
    assert v.request_once(v.API[0], 10) == (status, b"", "")
    assert connection.request.call_args.args[:2] == (
        "GET",
        "/v0/postings/drivetrain?mode=json&skip=0&limit=100",
    )
    response.read1.assert_not_called()
    headers = connection.request.call_args.kwargs["headers"]
    assert "Cookie" not in headers and "Authorization" not in headers


@pytest.mark.parametrize(
    "value",
    [
        "https://cdn.invalid/x.js?token=secret",
        "https://cdn.invalid/x.js?dpl=unreviewed",
        "javascript:evil()",
        "https://u@cdn.invalid/x.js",
        "https://cdn.invalid/auth/token.js",
        "https://cdn.invalid/escaped.js\\",
        "https://cdn.invalid\\",
        "https://cdn.invalid/white space.js",
        "https://cdn.invalid/x\n.js",
        "https://cdn.invalid%2fexample/x.js",
    ],
)
def test_sensitive_or_unsupported_reference_suppressed(value):
    assert v.safe_reference(v.INVENTORY[1], value) is None


def test_inventory_only_literal_references_no_computed_endpoints():
    p = v.ResourceInventory(v.INVENTORY[1])
    p.feed("""<script src="/_next/static/a.js"></script><link rel="modulepreload" href="/b.js">
       <script>var prefix='https://cdn.invalid/';fetch('/api/explicit');
         var derived=prefix+'secret.js';</script>
       <iframe src="https://frame.invalid/page"></iframe>""")
    result = p.report()
    urls = [r["url"] for r in result["resources"]]
    assert "https://www.theinterviews.ai/_next/static/a.js" in urls
    assert "https://www.theinterviews.ai/api/explicit" in urls
    assert not any(u.endswith("secret.js") for u in urls)
    assert result["unresolved_loader_count"] == 1 and result["scripts_downloaded"] == 0
    assert all(not r["execution_authorized"] for r in result["resources"])


def test_api_denial_stops_without_substitution(tmp_path):
    transport = Mock(return_value=(403, b"", ""))
    path = tmp_path / "api.json"
    v.api_smoke(path, transport)
    report = json.loads(path.read_text())
    assert len(report["requests"]) == 1 and transport.call_count == 1
    assert report["results"][0]["status"] == "stopped"


def test_api_timeout_retains_unknown_attempt_and_stops_batch(tmp_path):
    transport = Mock(side_effect=SourceError("request_deadline"))
    path = tmp_path / "api.json"
    v.api_smoke(path, transport)
    report = json.loads(path.read_text())
    assert transport.call_count == 1
    assert report["requests"][0]["status"] == "intent"
    assert report["results"][0]["reason"] == "request_deadline"
    assert report["status"] == "completed_no_replay"


def test_api_uses_adapter_normalization_without_extra_fetch(tmp_path):
    row = {
        "id": "intern",
        "text": "Synthetic AI Intern",
        "categories": {"location": "India"},
        "hostedUrl": "https://jobs.lever.co/drivetrain/intern",
        "applyUrl": "https://jobs.lever.co/drivetrain/intern/apply",
    }

    def transport(url, timeout):
        return (
            (200, json.dumps([row]).encode(), "application/json")
            if url == v.API[0]
            else (403, b"", "")
        )

    path = tmp_path / "api.json"
    v.api_smoke(path, transport)
    report = json.loads(path.read_text())
    assert len(report["requests"]) == 2
    assert report["results"][0]["jobs"][0]["external_id"] == "intern"
    assert report["results"][1]["reason"] == "source_access_denied"


def test_inventory_robots_disallow_stops_before_document(tmp_path):
    transport = Mock(return_value=(200, b"User-agent: *\nDisallow: /", "text/plain"))
    path = tmp_path / "inventory.json"
    v.inventory(path, transport)
    report = json.loads(path.read_text())
    assert len(report["requests"]) == 1 and transport.call_count == 1
    assert report["results"][0]["reason"] == "robots_disallowed"


def test_sizes_and_source_deadlines(tmp_path):
    b, now = budget(tmp_path)
    with pytest.raises(SourceError, match="response_size"):
        b.get(v.API[0], lambda *a: (200, b"x" * (v.MAX_BYTES + 1), "application/json"))
    now[0] = 121
    with pytest.raises(SourceError, match="deadline"):
        b.get(v.API[3], Mock())
