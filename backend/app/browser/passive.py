"""One approved cache-only passive render. No application lifecycle or credentials."""

import hashlib
import json
import os
import re
import socket
import socketserver
import threading
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from app.adapters.controlled_verification import safe_reference
from app.browser.compatibility import analyze_schema
from app.browser.inspection import (
    AGENT,
    MAX_BYTES,
    ROOT,
    InspectionBlocked,
    PinnedHTTPS,
    clean,
    need,
    public_addresses,
    robots_policy,
)

MANIFEST = ROOT / "config/passive_dynamic_inspection_proposal.json"
APPROVED_MANIFEST = "7e6746f19e2af4ac21167f6952f5a1976a9d018c98d2e5b6296c540e3f346dc7"
HOST = "https://www.theinterviews.ai"
DOCUMENT = HOST + "/careers/ai-engineering-intern-voice-agents-india"
URLS = (
    HOST + "/robots.txt",
    DOCUMENT,
    HOST + "/_next/static/css/1e27647dc8648da5.css",
    HOST + "/_next/static/css/f31b5b2cc25f9c4c.css",
    HOST + "/_next/static/chunks/4bd1b696-9cd0f2c704bcad04.js",
    HOST + "/_next/static/chunks/8732-b22d88f408c89c95.js",
    HOST + "/_next/static/chunks/main-app-340938f2b4d275d1.js",
    HOST + "/_next/static/chunks/polyfills-42372ed130431b0a.js",
    HOST + "/_next/static/chunks/webpack-5841e5c2ea82a418.js",
)
MIME = {
    "policy": {"text/plain"},
    "document": {"text/html"},
    "stylesheet": {"text/css"},
    "script": {"text/javascript", "application/javascript"},
}
ROLES = dict(
    zip(URLS, ["policy", "document", "stylesheet", "stylesheet"] + ["script"] * 5, strict=True)
)
CSP = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "connect-src 'none'; img-src 'none'; font-src 'none'; frame-src 'none'; "
    "worker-src 'none'; object-src 'none'; form-action 'none'; base-uri 'none'"
)


def fetch(url, timeout):
    """One pinned GET, no redirects, cookies, auth, proxy or retry."""
    need(url in URLS and 0 < timeout <= 15, "unapproved_request")
    start = time.monotonic()
    parts = urlsplit(url)
    address = public_addresses(parts.hostname, min(5, timeout))[0]
    remaining = timeout - (time.monotonic() - start)
    need(remaining > 0, "request_deadline")
    conn = PinnedHTTPS(parts.hostname, address, remaining)

    def close():
        if conn.sock:
            try:
                conn.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        conn.close()

    timer = threading.Timer(remaining, close)
    timer.daemon = True
    timer.start()
    try:
        conn.request(
            "GET",
            parts.path + ("?" + parts.query if parts.query else ""),
            headers={
                "User-Agent": AGENT,
                "Accept-Encoding": "identity",
                "Connection": "close",
                "Accept": ", ".join(sorted(MIME[ROLES[url]])),
            },
        )
        response = conn.getresponse()
        if response.status == 429:
            error = InspectionBlocked("http_429")
            error.retry_after = response.getheader("Retry-After")
            raise error
        need(response.status == 200, "http_" + str(response.status))
        need(response.getheader("Content-Encoding", "identity") == "identity", "encoded_body")
        length = response.getheader("Content-Length")
        need(length is None or (length.isdigit() and int(length) <= MAX_BYTES), "response_size")
        kind = response.getheader("Content-Type", "").split(";")[0].lower()
        need(kind in MIME[ROLES[url]], "unsupported_content_type")
        body = bytearray()
        while True:
            need(time.monotonic() - start < timeout, "request_deadline")
            block = response.read1(min(65536, MAX_BYTES + 1 - len(body)))
            if not block:
                break
            body.extend(block)
            need(len(body) <= MAX_BYTES, "response_size")
        return bytes(body), kind
    finally:
        timer.cancel()
        close()


class Batch:
    def __init__(self, path, *, clock=time.monotonic, sleep=time.sleep):
        need(
            hashlib.sha256(MANIFEST.read_bytes()).hexdigest() == APPROVED_MANIFEST,
            "manifest_changed",
        )
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        need(tuple(r["url"] for r in manifest["urls"]) == URLS, "manifest_changed")
        self.path, self.clock, self.sleep = Path(path), clock, sleep
        self.started, self.last = clock(), None
        self.data = {
            "mode": "approved_passive_dynamic",
            "status": "running",
            "requests": [],
            "started_at": datetime.now(UTC).isoformat(),
            "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
            "approval": "User approved exact nine-GET passive proposal; no Phase 5E",
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("x", encoding="utf-8") as f:
            json.dump(self.data, f)
            f.flush()
            os.fsync(f.fileno())

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.path)

    def remaining(self):
        return 180 - (self.clock() - self.started)

    def get(self, url, transport, interval=10):
        need(url in URLS, "unapproved_url")
        need(len(self.data["requests"]) < 9, "request_budget")
        need(not any(r["url"] == url for r in self.data["requests"]), "replay_refused")
        wait = max(
            0, (self.last + max(10, interval) - self.clock()) if self.last is not None else 0
        )
        need(self.remaining() > wait, "batch_deadline")
        if wait:
            self.sleep(wait)
        self.last = self.clock()
        r = {"url": url, "method": "GET", "status": "intent", "at": datetime.now(UTC).isoformat()}
        self.data["requests"].append(r)
        self.save()
        body, kind = transport(url, min(15, self.remaining()))
        need(len(body) <= MAX_BYTES, "response_size")
        need(kind in MIME[ROLES[url]], "unsupported_content_type")
        r.update(status=200, bytes=len(body), sha256=hashlib.sha256(body).hexdigest(), mime=kind)
        self.save()
        return body, kind


class StaticSummary(HTMLParser):
    """Static baseline without allocating a second browser context."""

    def __init__(self):
        super().__init__()
        self.forms = 0
        self.fields = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.forms += 1
        if tag in {"input", "textarea", "select"} or a.get("role") in {"combobox", "listbox"}:
            need(len(self.fields) < 300, "field_limit")
            self.fields.append(
                {
                    "tag": tag,
                    "type": a.get("type", "text" if tag == "input" else tag),
                    "required": "required" in a,
                    "aria_required": a.get("aria-required"),
                    "role": a.get("role"),
                    "accept": clean(a.get("accept", ""), 100),
                }
            )


class DenyProxy(socketserver.ThreadingTCPServer):
    """Loopback sink: can reject browser traffic but has no upstream transport."""

    daemon_threads = True
    allow_reuse_address = False

    def __init__(self):
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                self.server.denied += 1
                self.request.settimeout(1)
                try:
                    self.request.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
                except OSError:
                    pass

        self.denied = 0
        super().__init__(("127.0.0.1", 0), Handler)


def can_serve(url, method, kind, main_frame, document_served, cache):
    if method != "GET" or not main_frame or url not in cache or url not in URLS[1:]:
        return False
    if kind == "document":
        return url == DOCUMENT and not document_served
    return kind in {"script", "stylesheet"} and ROLES.get(url) == kind


SNAPSHOT = r"""() => {
 const controls=[...document.querySelectorAll(
   'input,textarea,select,[role=combobox],[role=listbox]')];
 const text=(document.body?.innerText||'').slice(0,200000);
 return {form_count:document.forms.length, fields:controls.slice(0,300).map((e,i)=>({
   key:'field_'+i, tag:e.tagName.toLowerCase(), type:e.type||e.tagName.toLowerCase(),
   label:(e.getAttribute('aria-label')||[...(e.labels||[])]
     .map(l=>l.textContent).join(' ')).slice(0,180),
   required:e.required===true, aria_required:e.getAttribute('aria-required'),
   role:e.getAttribute('role'), accept:(e.getAttribute('accept')||'').slice(0,100),
   multiple:e.multiple===true, disabled:e.disabled===true,
   hidden:e.hidden||e.type==='hidden'||getComputedStyle(e).display==='none',
   aria_invalid:e.getAttribute('aria-invalid'),
   conditional_hint:e.hasAttribute('data-condition')||e.hasAttribute('aria-controls'),
   size_hint:(e.parentElement?.textContent||'').slice(0,300)
     .match(/\d+(?:\.\d+)?\s*(?:MB|KB|bytes)\b/gi)?.join(' ')||'',
   option_count:e.options?.length||0
 })), control_count:controls.length,
 validation_indicator_count:document.querySelectorAll('[aria-invalid=true],[role=alert]').length,
 conditional_structure_count:document.querySelectorAll('[data-condition],[aria-controls],[hidden]').length,
 gate_hints:['authentication','captcha','otp','assessment','personal_declaration'].filter(k=>({
 authentication:/sign in|log in|login|magic link/i, captcha:/captcha|verify you are human/i,
 otp:/one.time (password|code)|verification code/i,
 assessment:/assessment|interview|practical task/i,
 personal_declaration:/consent|privacy notice|certify|work authorization/i})[k].test(text)),
 button_count:document.querySelectorAll('button,input[type=submit]').length,
 iframe_count:document.querySelectorAll('iframe').length,
 script_count:document.scripts.length
 }; }"""


def compatibility_evidence(initial, final, blocked, errors):
    """An empty/broken render is a manual blocker, never a compatible empty form."""
    result = analyze_schema(final)
    reasons = []
    if not final.get("fields"):
        reasons.append("no_observable_settled_fields")
    if blocked:
        reasons.append("unresolved_runtime_dependencies")
    if errors:
        reasons.append("page_script_errors")
    result["inspection_blockers"] = reasons
    result["manual_intervention"] = result["manual_intervention"] or bool(reasons)
    return {"initial": analyze_schema(initial), "settled": result}


def render(cache, timeout=45):
    from playwright.sync_api import sync_playwright

    need(DOCUMENT in cache and set(cache) <= set(URLS[1:]), "invalid_cache")
    need(0 < timeout <= 45, "browser_deadline")
    for url, (body, kind) in cache.items():
        need(len(body) <= MAX_BYTES and kind in MIME[ROLES[url]], "invalid_cache")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
    baseline = StaticSummary()
    baseline.feed(cache[DOCUMENT][0].decode("utf-8", errors="replace"))
    proxy = DenyProxy()
    thread = threading.Thread(target=proxy.serve_forever, daemon=True)
    thread.start()
    blocked, served, errors = [], [], []
    with sync_playwright() as pw:
        browser = None
        try:
            browser = pw.chromium.launch(
                headless=True,
                timeout=min(10000, timeout * 1000),
                proxy={
                    "server": f"http://127.0.0.1:{proxy.server_address[1]}",
                    "bypass": "<-loopback>",
                },
                args=[
                    "--disable-background-networking",
                    "--disable-quic",
                    "--host-resolver-rules=MAP * ~NOTFOUND",
                    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                ],
            )
            context = browser.new_context(
                java_script_enabled=True,
                offline=True,
                service_workers="block",
                accept_downloads=False,
            )
            context.route_web_socket("**/*", lambda ws: ws.close())
            context.add_init_script("""window.open=()=>null;
                for(const n of ['RTCPeerConnection','webkitRTCPeerConnection'])
                  Object.defineProperty(window,n,{value:undefined,configurable:false});""")
            page = context.new_page()
            context.on("page", lambda p: p.close() if p != page else None)
            page.on("download", lambda d: d.cancel())
            page.on(
                "pageerror",
                lambda e: errors.append("page_script_error") if len(errors) < 50 else None,
            )

            def route(r):
                q = r.request
                try:
                    main = q.frame == page.main_frame
                except Exception:
                    main = False
                if can_serve(q.url, q.method, q.resource_type, main, DOCUMENT in served, cache):
                    body, kind = cache[q.url]
                    if len(served) >= 100:
                        r.abort()
                        return
                    served.append(q.url)
                    r.fulfill(
                        status=200,
                        body=body,
                        content_type=kind,
                        headers={
                            "Content-Security-Policy": CSP,
                            "Referrer-Policy": "no-referrer",
                            "X-Content-Type-Options": "nosniff",
                        },
                    )
                else:
                    if len(blocked) < 200:
                        blocked.append(
                            {
                                "url": safe_reference(DOCUMENT, q.url),
                                "resource_type": q.resource_type,
                                "method": q.method,
                            }
                        )
                    r.abort()

            context.route("**/*", route)
            page.set_default_timeout(min(5000, timeout * 1000))
            page.goto(DOCUMENT, wait_until="domcontentloaded", timeout=min(15000, timeout * 1000))
            initial = page.evaluate(SNAPSHOT)
            page.wait_for_timeout(min(1500, timeout * 100))
            final = page.evaluate(SNAPSHOT)
            need(final["control_count"] <= 300, "field_limit")
            for sample in [initial, final]:
                for field in sample["fields"]:
                    field["label"] = clean(field["label"])
                    field["size_hint"] = clean(field["size_hint"])
                    field["accept"] = clean(field["accept"], 100)
            result = {
                "static": {"form_count": baseline.forms, "fields": baseline.fields},
                "initial_dom": initial,
                "settled_dom": final,
                "compatibility": compatibility_evidence(initial, final, blocked, errors),
                "served_from_cache": sorted(set(served)),
                "blocked_requests": blocked,
                "script_error_count": len(errors),
                "proxy_rejections": proxy.denied,
                "browser_sessions": 1,
                "upstream_browser_requests": 0,
                "form_interactions": 0,
                "server_validation": "unverified",
                "dynamic_completion": "partial_dependency_limited",
            }
            context.close()
            return result
        finally:
            if browser:
                browser.close()
            proxy.shutdown()
            proxy.server_close()
            thread.join(timeout=2)


def run(path, transport=fetch, inspector=render, *, watchdog=False):
    batch = Batch(path)
    cache = {}
    timer = None
    try:
        policy, _ = batch.get(URLS[0], transport)
        interval = 10
        for url in URLS[1:]:
            permit, delay = robots_policy(policy, url)
            need(permit, "robots_disallowed")
            interval = max(interval, delay)
        batch.data["policy"] = "all_eight_paths_allowed_by_observed_robots"
        batch.save()
        for url in URLS[1:]:
            cache[url] = batch.get(url, transport, interval)
            if url == DOCUMENT:
                need(
                    not re.search(
                        rb"<title[^>]*>\s*(?:access denied|just a moment|sign in)",
                        cache[url][0],
                        re.I,
                    ),
                    "access_challenge",
                )
        batch.data["status"] = "browser_started"
        batch.save()
        need(batch.remaining() > 0, "batch_deadline")
        limit = min(45, batch.remaining())
        if watchdog:
            # Only in the gated owned child. Parent kills its remaining browser descendants.
            timer = threading.Timer(limit, lambda: os._exit(92))
            timer.daemon = True
            timer.start()
        batch.data["inspection"] = inspector(cache, limit)
        batch.data["status"] = "completed_no_replay"
    except Exception as exc:
        batch.data.update(
            status="stopped_no_replay",
            reason=str(exc) if isinstance(exc, InspectionBlocked) else type(exc).__name__,
        )
    finally:
        if timer:
            timer.cancel()
        cache.clear()
        batch.data["elapsed_seconds"] = round(batch.clock() - batch.started, 3)
        batch.save()
    return batch.data
