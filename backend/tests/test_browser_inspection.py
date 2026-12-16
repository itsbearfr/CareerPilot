"""All tests are synthetic/offline; no public fetch function is invoked."""

import json
from unittest.mock import Mock

import pytest
from app.browser import inspection as m


@pytest.mark.parametrize("url", m.URLS)
def test_exact_allowlist_and_methods(url):
    assert m.allowed(url) and m.allowed(m.policy_url(url))
    for invalid in [
        url + "?send=1",
        url + "/apply",
        url + "#x",
        url.replace("https://", "http://"),
        url.replace("https://", "https://x@"),
    ]:
        assert not m.allowed(invalid)
    for method in ["POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]:
        assert not m.allowed(url, method)


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.1.1", "169.254.169.254", "::1", "fc00::1"])
def test_private_dns_denied(monkeypatch, ip):
    monkeypatch.setattr(m.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 443))])
    with pytest.raises(m.InspectionBlocked, match="non_public_dns"):
        m.public_addresses("host.example")


def test_pinned_address_retains_tls_hostname(monkeypatch):
    raw, tls = Mock(), Mock()
    create = Mock(return_value=raw)
    monkeypatch.setattr(m.socket, "create_connection", create)
    conn = m.PinnedHTTPS("example.com", "8.8.8.8", 5)
    conn._context = tls
    conn.connect()
    create.assert_called_once_with(("8.8.8.8", 443), 5)
    tls.wrap_socket.assert_called_once_with(raw, server_hostname="example.com")


@pytest.mark.parametrize(
    "body,permit,delay",
    [
        (b"User-agent: *\nDisallow: /", False, 10),
        (b"User-agent: *\nDisallow: /careers/*\nAllow: /careers/ai-ml-intern$", True, 10),
        (b"User-agent: *\nDisallow: /careers/*$", False, 10),
        (b"User-agent: *\nCrawl-delay: 30\nRequest-rate: 1/40", True, 40),
        (
            b"User-agent: *\nDisallow: /\nUser-agent: CareerPilotStaticInspection\nAllow: /",
            True,
            10,
        ),
        (b"User-agent: OtherBot\nDisallow: /", True, 10),
    ],
)
def test_robots_longest_rules_delays_and_agent_groups(body, permit, delay):
    assert m.robots_policy(body, m.URLS[1]) == (permit, delay)


@pytest.mark.parametrize(
    "body",
    [
        b"<html>challenge</html>",
        b"User-agent: *\nCrawl-delay: later",
        b"User-agent: *\nRequest-rate: 0/2",
    ],
)
def test_ambiguous_policy_fails_closed(body):
    with pytest.raises(m.InspectionBlocked):
        m.robots_policy(body, m.URLS[0])


def fake_batch(tmp_path):
    now = [0.0]
    batch = m.Batch(
        tmp_path / "batch.json",
        clock=lambda: now[0],
        sleeper=lambda seconds: now.__setitem__(0, now[0] + seconds),
    )
    return batch, now


def test_durable_request_intent_and_no_replay(tmp_path):
    batch, now = fake_batch(tmp_path)
    batch.begin(m.URLS[0])

    def lost_ack(*args):
        assert json.loads(batch.journal.read_text())["requests"][0]["status"] == "intent"
        raise OSError("synthetic")

    with pytest.raises(OSError):
        batch.get(m.policy_url(m.URLS[0]), lost_ack)
    with pytest.raises(m.InspectionBlocked, match="duplicate_get"):
        batch.get(m.policy_url(m.URLS[0]), Mock())
    with pytest.raises(FileExistsError):
        m.Batch(batch.journal)
    with pytest.raises(m.InspectionBlocked, match="target_already_attempted"):
        batch.begin(m.URLS[0])


def test_request_limits_and_source_delay(tmp_path):
    batch, now = fake_batch(tmp_path)
    batch.begin(m.URLS[0])
    transport = Mock(return_value=(200, b"", "text/plain"))
    batch.get(m.policy_url(m.URLS[0]), transport)
    batch.get(m.URLS[0], transport, interval=20)
    assert now[0] == 20 and transport.call_count == 2
    with pytest.raises(m.InspectionBlocked, match="request_budget"):
        batch.get(m.URLS[0], transport)
    batch.begin(m.URLS[1])
    now[0] += 61
    with pytest.raises(m.InspectionBlocked):
        batch.get(m.URLS[1], transport)


def test_wrong_target_size_and_batch_timeout(tmp_path):
    batch, now = fake_batch(tmp_path)
    batch.begin(m.URLS[0])
    with pytest.raises(m.InspectionBlocked, match="wrong_target"):
        batch.get(m.URLS[1], Mock())
    with pytest.raises(m.InspectionBlocked, match="response_size"):
        batch.get(m.URLS[0], lambda *a: (200, b"x" * (m.MAX_BYTES + 1), "text/html"))
    now[0] = 901
    with pytest.raises(m.InspectionBlocked, match="batch_limit"):
        batch.begin(m.URLS[1])


@pytest.mark.parametrize("status", [301, 302, 401, 403, 404, 429, 500])
def test_transport_never_follows_redirect_or_reads_denied_body(monkeypatch, status):
    response = Mock(status=status)
    conn = Mock(sock=None)
    conn.getresponse.return_value = response
    monkeypatch.setattr(m, "public_addresses", lambda *a: ["8.8.8.8"])
    monkeypatch.setattr(m, "PinnedHTTPS", lambda *a: conn)
    assert m.fetch(m.URLS[0], 5) == (status, b"", "")
    response.read1.assert_not_called()
    assert conn.request.call_count == 1
    assert conn.request.call_args.args[0] == "GET"
    assert "Authorization" not in conn.request.call_args.kwargs["headers"]
    assert "Cookie" not in conn.request.call_args.kwargs["headers"]


@pytest.mark.parametrize(
    "headers,body,error",
    [
        ({"Content-Encoding": "gzip"}, b"", "encoded_body"),
        ({"Content-Length": str(m.MAX_BYTES + 1)}, b"", "response_size"),
        ({"Content-Type": "application/pdf"}, b"", "unsupported_content_type"),
        ({"Content-Type": "text/html"}, b"x" * (m.MAX_BYTES + 1), "response_size"),
    ],
)
def test_transport_rejects_oversize_encoded_or_nonhtml(monkeypatch, headers, body, error):
    response = Mock(status=200)
    response.getheader.side_effect = lambda name, default=None: headers.get(name, default)
    response.read1.side_effect = [body, b""]
    conn = Mock(sock=None)
    conn.getresponse.return_value = response
    monkeypatch.setattr(m, "public_addresses", lambda *a: ["8.8.8.8"])
    monkeypatch.setattr(m, "PinnedHTTPS", lambda *a: conn)
    with pytest.raises(m.InspectionBlocked, match=error):
        m.fetch(m.URLS[0], 5)


@pytest.mark.browser
def test_static_browser_blocks_scripts_frames_refresh_and_form_effects():
    html = b"""<html><title>Synthetic internship</title><h1>AI internship</h1>
      <script>document.body.innerHTML='EXECUTED';fetch('https://forbidden.invalid/send')</script>
      <img src="https://forbidden.invalid/upload"><iframe src="https://forbidden.invalid/login">
      </iframe><form method="post" action="https://forbidden.invalid/submit">
      <label>Name<input name="name" value="secret@example.invalid" required></label>
      <label>Resume<input type="file" accept=".pdf,.docx" required></label>
      <label>Graduation<select required><option>Select</option>
      <option>2028</option></select></label>
      <label>Consent<input type="checkbox" required></label><button>Submit</button></form>
      <p>OTP verification code; login; CAPTCHA; assessment; privacy notice</p></html>"""
    report = m.inspect_html(m.URLS[0], html)
    assert report["headings"] == ["AI internship"]
    assert "EXECUTED" not in str(report)
    assert "secret@example.invalid" not in json.dumps(report)
    assert report["remote_browser_requests"] == 0
    assert report["forms"][0]["method"] == "post"
    assert report["forms"][0]["fields"][1]["accept"] == ".pdf,.docx"
    assert len(report["manual_gate_hints"]) == 5
    assert report["forms"][0]["fields"][2]["options"] == ["Select", "2028"]


@pytest.mark.browser
def test_javascript_only_shell_is_not_a_verified_listing():
    report = m.inspect_html(
        m.URLS[4], b"<html><body><script>renderInternship()</script></body></html>"
    )
    assert not report["listing_text_present"]
    assert not report["forms"] and report["dynamic_behavior"] == "unobserved"


def test_robots_denial_prevents_document_and_browser(monkeypatch, tmp_path):
    transport = Mock(return_value=(200, b"User-agent: *\nDisallow: /", "text/plain"))
    inspector = Mock()
    report = m.run_batch(tmp_path / "batch.json", transport, inspector)
    assert transport.call_count == 6 and inspector.call_count == 0
    assert all(r["reason"] == "robots_disallowed" for r in report["results"])


def test_manifest_is_inert_and_matches_hardcoded_approval():
    manifest = json.loads(m.MANIFEST.read_text())
    assert not manifest["enabled"]
    assert tuple(t["document_url"] for t in manifest["targets"]) == m.URLS
    assert manifest["max_batch_requests"] == 24


@pytest.mark.browser
@pytest.mark.parametrize(
    "case",
    json.loads((m.ROOT / "backend/fixtures/phase5d_static_structures.json").read_text())["cases"],
    ids=lambda case: case["id"],
)
def test_observed_patterns_preserve_required_uncertainty(case):
    report = m.inspect_html(m.URLS[0], case["html"].encode())
    fields = report["forms"][0]["fields"]
    assert [f["required"] for f in fields] == case["native_required"]
    assert [f["aria_required"] for f in fields] == case["aria_required"]
    assert report["remote_browser_requests"] == 0
    if case["id"] == "aria_combobox_and_unlabelled_auxiliary":
        assert report["dynamic_hints"] == 1
        assert fields[1]["label"] == ""


def test_slow_source_cannot_extend_attempt(tmp_path):
    batch, now = fake_batch(tmp_path)
    batch.begin(m.URLS[0])
    batch.get(m.policy_url(m.URLS[0]), lambda *a: (200, b"", "text/plain"))
    transport = Mock()
    with pytest.raises(m.InspectionBlocked, match="rate_limit_exceeds_deadline"):
        batch.get(m.URLS[0], transport, interval=120)
    transport.assert_not_called()


@pytest.mark.browser
def test_meta_refresh_cannot_fetch_another_document():
    # Aborted navigation may throw or leave the original static DOM; neither fetches externally.
    body = (
        b'<meta http-equiv="refresh" content="0;url=https://forbidden.invalid/change"><h1>Safe</h1>'
    )
    from playwright.sync_api import Error

    try:
        result = m.inspect_html(m.URLS[0], body)
    except Error:
        return
    assert result["remote_browser_requests"] == 0
    assert result["headings"] == ["Safe"]
