"""Synthetic cache/transport only; no public fetches or employer scripts."""

import json
import os
import subprocess
import sys
from unittest.mock import Mock

import pytest
from app.browser import passive as p
from app.browser.inspection import InspectionBlocked


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
def test_non_get_never_served(method):
    assert not p.can_serve(p.DOCUMENT, method, "document", True, False, {p.DOCUMENT: None})


@pytest.mark.parametrize("kind", ["fetch", "xhr", "ping", "image", "font", "other", "websocket"])
def test_data_even_allowlisted_not_served(kind):
    assert not p.can_serve(p.URLS[4], "GET", kind, True, True, {p.URLS[4]: None})


@pytest.mark.parametrize(
    "url", [p.DOCUMENT + "?x=1", p.DOCUMENT + "/apply", "https://else.invalid/a.js"]
)
def test_unknown_url_even_in_cache_refused(url):
    assert not p.can_serve(url, "GET", "script", True, True, {url: None})


def test_navigation_frames_and_resource_types():
    cache = {p.DOCUMENT: None, p.URLS[4]: None}
    assert p.can_serve(p.DOCUMENT, "GET", "document", True, False, cache)
    assert not p.can_serve(p.DOCUMENT, "GET", "document", True, True, cache)
    assert not p.can_serve(p.URLS[4], "GET", "script", False, True, cache)
    assert not p.can_serve(p.URLS[4], "GET", "stylesheet", True, True, cache)
    assert p.can_serve(p.URLS[4], "GET", "script", True, True, cache)


def test_batch_budgets_and_no_replay(tmp_path):
    now = [0.0]
    batch = p.Batch(
        tmp_path / "batch.json",
        clock=lambda: now[0],
        sleep=lambda n: now.__setitem__(0, now[0] + n),
    )

    def transport(url, timeout):
        assert json.loads(batch.path.read_text())["requests"][-1]["status"] == "intent"
        return b"synthetic", sorted(p.MIME[p.ROLES[url]])[0]

    for url in p.URLS:
        batch.get(url, transport)
    assert now[0] == 80 and len(batch.data["requests"]) == 9
    with pytest.raises(InspectionBlocked, match="request_budget"):
        batch.get(p.DOCUMENT, transport)
    with pytest.raises(FileExistsError):
        p.Batch(batch.path)


def test_policy_denies_assets_before_fetch(tmp_path):
    transport = Mock(return_value=(b"User-agent: *\nDisallow: /_next/", "text/plain"))
    inspector = Mock()
    result = p.run(tmp_path / "b.json", transport, inspector)
    assert result["reason"] == "robots_disallowed" and transport.call_count == 1
    inspector.assert_not_called()


def test_manifest_change_rejected_before_journal(tmp_path, monkeypatch):
    m = tmp_path / "manifest.json"
    m.write_text("{}")
    monkeypatch.setattr(p, "MANIFEST", m)
    with pytest.raises(InspectionBlocked, match="manifest_changed"):
        p.Batch(tmp_path / "b.json")
    assert not (tmp_path / "b.json").exists()


def test_static_baseline_no_values():
    s = p.StaticSummary()
    s.feed(
        '<form><input type="email" required value="private@example.invalid">'
        '<input type="file" accept=".pdf"><div role="combobox"></div></form>'
    )
    assert s.forms == 1 and len(s.fields) == 3
    assert "private" not in json.dumps(s.fields)


def test_passive_browser_cache_and_network_denial():
    # Invented hostile script exercises the network boundary; no public bytes are used.
    html = f'''<html><body><form><label>Email<input type=email required></label>
    <input type=file accept=.pdf></form><script src="{p.URLS[4]}"></script>
    <script src="{p.HOST}/unapproved-runtime.js"></script>
    <script>fetch('{p.URLS[4]}').catch(()=>{{}});
    fetch('https://outside.invalid/blocked',{{method:'POST'}}).catch(()=>{{}});
    navigator.sendBeacon('https://outside.invalid/beacon','x');
    try {{ new WebSocket('wss://outside.invalid/ws'); }} catch(e) {{}}
    try {{ navigator.serviceWorker.register('/worker.js'); }} catch(e) {{}}
    window.open('https://outside.invalid/popup');</script></body></html>'''
    js = b"document.querySelector('form').insertAdjacentHTML('beforeend', '<input type=tel>');"
    result = p.render(
        {p.DOCUMENT: (html.encode(), "text/html"), p.URLS[4]: (js, "text/javascript")}, 30
    )
    assert result["browser_sessions"] == 1 and result["upstream_browser_requests"] == 0
    assert result["static"]["form_count"] == result["settled_dom"]["form_count"] == 1
    assert len(result["static"]["fields"]) == 2
    assert len(result["settled_dom"]["fields"]) == 3
    assert set(result["served_from_cache"]) == {p.DOCUMENT, p.URLS[4]}
    assert result["form_interactions"] == 0
    assert result["compatibility"]["settled"]["execution_authorized"] is False
    assert any(x["url"] == p.HOST + "/unapproved-runtime.js" for x in result["blocked_requests"])


def test_browser_rejects_nonapproved_cache_before_launch():
    with pytest.raises(InspectionBlocked, match="invalid_cache"):
        p.render(
            {p.DOCUMENT: (b"x", "text/html"), "https://other.invalid": (b"x", "text/javascript")}
        )


def test_batch_timeout_before_request(tmp_path):
    now = [0.0]
    b = p.Batch(tmp_path / "b.json", clock=lambda: now[0])
    now[0] = 181
    transport = Mock()
    with pytest.raises(InspectionBlocked, match="batch_deadline"):
        b.get(p.DOCUMENT, transport)
    transport.assert_not_called()


@pytest.mark.parametrize("status", [301, 403, 404, 429, 500])
def test_public_transport_stops_status_without_body_or_redirect(monkeypatch, status):
    conn = Mock(sock=None)
    response = Mock(status=status)
    conn.getresponse.return_value = response
    monkeypatch.setattr(p, "public_addresses", lambda *a: ["8.8.8.8"])
    monkeypatch.setattr(p, "PinnedHTTPS", lambda *a: conn)
    with pytest.raises(InspectionBlocked, match="http_" + str(status)):
        p.fetch(p.URLS[4], 15)
    response.read1.assert_not_called()
    assert conn.request.call_count == 1


@pytest.mark.parametrize(
    "body,kind,error",
    [
        (b"x" * (p.MAX_BYTES + 1), "text/html", "response_size"),
        (b"x", "application/json", "unsupported_content_type"),
    ],
)
def test_batch_response_limits(tmp_path, body, kind, error):
    batch = p.Batch(tmp_path / "b.json")
    with pytest.raises(InspectionBlocked, match=error):
        batch.get(p.DOCUMENT, lambda *a: (body, kind))
    assert json.loads(batch.path.read_text())["requests"][0]["status"] == "intent"


def test_owned_hung_passive_browser_is_terminated():
    from app.browser.supervised import OwnedJob

    code = """import sys
sys.stdin.readline()
from app.browser.passive import render, DOCUMENT
render({DOCUMENT:(b'<script>while(true){}</script>', 'text/html')}, 30)
"""
    job = OwnedJob()
    child = subprocess.Popen(
        [sys.executable, "-c", code],
        cwd=p.ROOT,
        env={**os.environ, "PYTHONPATH": str(p.ROOT / "backend")},
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        job.assign(child)
        with pytest.raises(subprocess.TimeoutExpired):
            child.communicate(b"SYNTHETIC_ONLY\n", timeout=6)
        assert job.counts()["owned_processes_total"] >= 3
        job.terminate()
        child.wait(timeout=5)
    finally:
        job.close()


def test_empty_failed_render_is_manual_blocker():
    result = p.compatibility_evidence({"fields": []}, {"fields": []}, [{"url": None}], ["error"])
    assert result["settled"]["manual_intervention"]
    assert result["settled"]["inspection_blockers"] == [
        "no_observable_settled_fields",
        "unresolved_runtime_dependencies",
        "page_script_errors",
    ]
    assert result["settled"]["execution_authorized"] is False


def test_initial_required_conflict_preserved_when_dynamic_fields_disappear():
    initial = {
        "fields": [{"key": "f", "label": "Synthetic name *", "type": "text", "required": False}]
    }
    result = p.compatibility_evidence(initial, {"fields": []}, [], [])
    assert result["initial"]["fields"][0]["required_conflict"]
    assert result["settled"]["manual_intervention"]
