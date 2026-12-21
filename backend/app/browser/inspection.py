"""One approved static inspection batch. No credentials, clicks or application lifecycle.

Network reads are brokered through pinned public IPs; Chromium remains offline. Documents
are held in memory only. No automatic retries, redirects, proxy, cookie jar or decompression.
"""

import hashlib
import http.client
import ipaddress
import json
import os
import queue
import re
import socket
import ssl
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "config/phase5d_inspection_allowlist.json"
AGENT = "CareerPilotStaticInspection/1.0"
MAX_BYTES = 2 * 1024 * 1024
URLS = (
    "https://www.theinterviews.ai/careers/ai-engineering-intern-voice-agents-india",
    "https://www.vishwonix.com/careers/ai-ml-intern",
    "https://etherealsoftech.com/internship/",
    "https://jobs.lever.co/drivetrain/bc1c17bc-86ac-4f00-a1e3-0eb85aae4fdc",
    "https://salesforce.wd12.myworkdayjobs.com/en-US/External_Career_Site/job/"
    "India---Bangalore/Summer-2027-Intern---Software-Engineer_JR337715",
    "https://job-boards.greenhouse.io/hackerrank/jobs/8229735",
)


class InspectionBlocked(ValueError):
    """Exceptions contain codes only, never raw bodies/headers."""


def need(condition, code):
    if not condition:
        raise InspectionBlocked(code)


def policy_url(url):
    return "https://" + urlsplit(url).netloc + "/robots.txt"


def allowed(url, method="GET"):
    return method == "GET" and url in (*URLS, *(policy_url(u) for u in URLS))


def public_addresses(host, timeout=5):
    # DNS resolution is bounded without leaving a non-daemon executor to hang shutdown.
    result = queue.Queue()

    def lookup():
        try:
            result.put(socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except OSError:
            result.put(None)

    threading.Thread(target=lookup, daemon=True).start()
    try:
        records = result.get(timeout=timeout)
    except queue.Empty:
        raise InspectionBlocked("dns_timeout") from None
    need(records, "dns_failed")
    addresses = list(dict.fromkeys(r[4][0] for r in records))
    need(all(ipaddress.ip_address(a).is_global for a in addresses), "non_public_dns")
    return addresses


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout):
        super().__init__(host, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        # Connect the validated literal address, retaining hostname TLS validation/SNI.
        raw = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def fetch(url, timeout):
    """Exactly one GET. Counted durably by Batch before this function is called."""
    need(allowed(url) and 0 < timeout <= 45, "request_not_allowed")
    started = time.monotonic()
    parts = urlsplit(url)
    addresses = public_addresses(parts.hostname, min(5, timeout))
    remaining = timeout - (time.monotonic() - started)
    need(remaining > 0, "request_timeout")
    conn = PinnedHTTPS(parts.hostname, addresses[0], remaining)

    def terminate():
        if conn.sock:
            try:
                conn.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        conn.close()

    timer = threading.Timer(remaining, terminate)
    timer.daemon = True
    timer.start()
    try:
        conn.request(
            "GET",
            parts.path,
            headers={
                "User-Agent": AGENT,
                "Accept-Encoding": "identity",
                "Connection": "close",
                "Accept": "text/plain" if parts.path == "/robots.txt" else "text/html",
            },
        )
        response = conn.getresponse()
        status = response.status
        # Redirects, access challenges and retry hints stop the target; don't read bodies.
        if status != 200:
            return status, b"", ""
        need(response.getheader("Content-Encoding", "identity") == "identity", "encoded_body")
        length = response.getheader("Content-Length")
        need(length is None or (length.isdigit() and int(length) <= MAX_BYTES), "response_size")
        content_type = response.getheader("Content-Type", "").split(";")[0].lower()
        expected = {"text/plain"} if parts.path == "/robots.txt" else {"text/html"}
        need(content_type in expected, "unsupported_content_type")
        chunks, size = [], 0
        while True:
            need(time.monotonic() - started < timeout, "request_timeout")
            block = response.read1(min(65536, MAX_BYTES + 1 - size))
            if not block:
                break
            size += len(block)
            need(size <= MAX_BYTES, "response_size")
            chunks.append(block)
        return status, b"".join(chunks), content_type
    finally:
        timer.cancel()
        terminate()


def robots_policy(body, url, *, require_rules=False):
    """Conservative robots matching, including wildcards/$ and longest matching rules."""
    text = body.decode("utf-8-sig", errors="strict")
    need("<html" not in text.lower() and "<!doctype" not in text.lower(), "invalid_robots")
    groups, agents, rules, delay, rate, has_rules = [], [], [], 0.0, 0.0, False
    for line in [*text.splitlines(), "User-agent: __end__"]:
        line = line.split("#", 1)[0].strip()
        if require_rules and line:
            need(
                ":" in line
                and line.split(":", 1)[0].strip().lower()
                in {"user-agent", "allow", "disallow", "crawl-delay", "request-rate", "sitemap"},
                "policy_inconclusive",
            )
        if not line or ":" not in line:
            continue
        key, value = (s.strip() for s in line.split(":", 1))
        key = key.lower()
        if require_rules and key not in {"user-agent", "sitemap"}:
            need(bool(agents), "policy_inconclusive")
        if require_rules and key == "user-agent":
            need(bool(value), "policy_inconclusive")
        if key == "user-agent":
            if has_rules:
                groups.append((agents, rules, delay, rate))
                agents, rules, delay, rate, has_rules = [], [], 0.0, 0.0, False
            agents.append(value.lower())
        elif agents and key in {"allow", "disallow", "crawl-delay", "request-rate"}:
            has_rules = True
            if key in {"allow", "disallow"} and value:
                need(value.startswith("/"), "unsupported_robots_rule")
                rules.append((key == "allow", value))
            elif key == "crawl-delay":
                need(bool(re.fullmatch(r"\d+(\.\d+)?", value)), "unsupported_crawl_delay")
                delay = max(delay, float(value))
            elif key == "request-rate":
                match = re.fullmatch(r"(\d+)/(\d+)", value)
                need(match and int(match[1]) > 0, "unsupported_request_rate")
                rate = max(rate, int(match[2]) / int(match[1]))
    selected = []
    best = -1
    for agents, rules, delay, rate in groups:
        specificity = max(
            (len(a) if a != "*" else 0 for a in agents if a == "*" or a in AGENT.lower()),
            default=-1,
        )
        if specificity > best:
            selected, best = [], specificity
        if specificity == best and best >= 0:
            selected.append((rules, delay, rate))
    if require_rules:
        need(bool(selected) and any(rules for rules, _, _ in selected), "policy_inconclusive")
    matches, interval = [], 10.0
    path = urlsplit(url).path
    if require_rules and urlsplit(url).query:
        path += "?" + urlsplit(url).query
    for rules, delay, rate in selected:
        interval = max(interval, delay, rate)
        for permit, pattern in rules:
            terminal = pattern.endswith("$")
            expression = re.escape(pattern[:-1] if terminal else pattern).replace(r"\*", ".*")
            if require_rules:
                need(pattern.count("*") <= 1 and len(pattern) <= 1024, "policy_inconclusive")
            matcher = re.compile("^" + expression + ("$" if terminal else ""))
            if matcher.match(path) or (
                require_rules and not permit and matcher.match(urlsplit(url).path)
            ):
                matches.append((len(pattern.replace("*", "").rstrip("$")), permit))
    return (not matches or max(matches)[1]), interval


class Batch:
    """One immutable run identity; interrupted or finished batches cannot be replayed."""

    def __init__(self, journal, *, clock=time.monotonic, sleeper=time.sleep):
        self.journal, self.clock, self.sleep = Path(journal), clock, sleeper
        self.started = clock()
        self.last = {}
        self.data = {
            "mode": "approved_static_inspection",
            "status": "running",
            "started_at": datetime.now(UTC).isoformat(),
            "requests": [],
            "results": [],
            "approval": "User approved exact six-page static plan in this session",
            "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        }
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        with self.journal.open("x", encoding="utf-8") as f:
            json.dump(self.data, f)  # An existing/uncertain run is never reset.
        self.target = None
        self.seen = set()
        self.attempt_start = None

    def save(self):
        tmp = self.journal.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.journal)

    def begin(self, url):
        # This implementation elects to use ONE attempt each, below the approved maxima.
        need(url in URLS and url not in self.seen, "target_already_attempted")
        need(len(self.seen) < 6 and self.clock() - self.started < 900, "batch_limit")
        self.seen.add(url)
        self.target, self.attempt_start = url, self.clock()

    def remaining(self):
        return min(900 - (self.clock() - self.started), 60 - (self.clock() - self.attempt_start))

    def get(self, url, transport=fetch, interval=10):
        need(self.target and url in {self.target, policy_url(self.target)}, "wrong_target")
        requests = self.data["requests"]
        need(
            len(requests) < 24 and sum(r["target"] == self.target for r in requests) < 2,
            "request_budget",
        )
        need(not any(r["url"] == url for r in requests), "duplicate_get")
        host = urlsplit(url).hostname
        wait = max(0, self.last.get(host, -100000) + interval - self.clock())
        need(wait < self.remaining(), "rate_limit_exceeds_deadline")
        while wait:
            self.sleep(wait)
            wait = max(0, self.last.get(host, -100000) + interval - self.clock())
            need(wait < self.remaining(), "rate_limit_exceeds_deadline")
        timeout = min(45, self.remaining())
        need(timeout > 0, "attempt_deadline")
        item = {
            "url": url,
            "target": self.target,
            "status": "intent",
            "at": datetime.now(UTC).isoformat(),
            "bytes": 0,
        }
        requests.append(item)
        self.last[host] = self.clock()
        self.save()  # Count before any DNS/network operation, including failed/uncertain requests.
        status, body, kind = transport(url, timeout)
        need(len(body) <= MAX_BYTES, "response_size")
        item.update(status=status, bytes=len(body))
        self.save()
        need(self.remaining() > 0, "attempt_deadline")
        return status, body, kind


def clean(text, limit=180):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email omitted]", text)
    return " ".join(text.split())[:limit]


def inspect_html(url, body, timeout=15):
    """Chromium parses genuine fetched HTML offline; arbitrary page JS never executes."""
    from playwright.sync_api import sync_playwright

    need(url in URLS and len(body) <= MAX_BYTES and 0 < timeout <= 60, "invalid_document")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / "private/phase5/browsers")
    blocked, served = [], []
    csp = (
        "default-src 'none'; script-src 'none'; style-src 'none'; connect-src 'none'; "
        "img-src 'none'; frame-src 'none'; object-src 'none'; form-action 'none'; base-uri 'none'"
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            timeout=min(10000, timeout * 1000),
            args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"],
        )
        try:
            context = browser.new_context(
                java_script_enabled=False,
                service_workers="block",
                accept_downloads=False,
                offline=True,
            )
            context.route_web_socket("**/*", lambda ws: ws.close())
            page = context.new_page()

            def route(r):
                request = r.request
                if (
                    not served
                    and request.url == url
                    and request.method == "GET"
                    and request.is_navigation_request()
                    and request.frame == page.main_frame
                ):
                    served.append(True)
                    r.fulfill(
                        status=200,
                        body=body,
                        content_type="text/html",
                        headers={"Content-Security-Policy": csp, "Referrer-Policy": "no-referrer"},
                    )
                else:
                    blocked.append(request.resource_type)
                    r.abort()

            context.route("**/*", route)
            page.set_default_timeout(min(5000, timeout * 1000))
            page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
            # This trusted extraction executes through DevTools; website scripts stay disabled.
            structure = page.evaluate("""() => ({
                title:document.title, headings:[...document.querySelectorAll('h1,h2')]
                    .slice(0,12).map(e=>e.textContent),
                forms:[...document.forms].slice(0,10).map(f=>({method:f.method,
                    fields:[...f.querySelectorAll('input,select,textarea')].slice(0,80).map(e=>({
                        tag:e.tagName.toLowerCase(),type:e.type,required:e.required,
                        aria_required:e.getAttribute('aria-required'),
                        label:e.getAttribute('aria-label')||[...(e.labels||[])].map(l=>l.textContent)
                            .join(' '),accept:e.getAttribute('accept'),multiple:e.multiple,
                        options:e.tagName==='SELECT'?[...e.options].slice(0,15).map(o=>o.text):[]
                    })),buttons:[...f.querySelectorAll('button,input[type=submit]')]
                        .slice(0,10).map(e=>({type:e.type,label:e.textContent||e.value}))})),
                standalone_controls:document.querySelectorAll('input,select,textarea').length,
                body_text:document.body?.innerText||'',
                iframe_count:document.querySelectorAll('iframe').length,
                script_count:document.scripts.length,
                dynamic_hints:document.querySelectorAll('[role=combobox],[role=listbox]').length
            })""")
            text = structure.pop("body_text")
            structure["title"] = clean(structure["title"])
            structure["headings"] = [clean(t) for t in structure["headings"]]
            for form in structure["forms"]:
                for field in form["fields"]:
                    field["label"] = clean(field["label"])
                    field["accept"] = clean(field["accept"] or "", 100)
                    field["options"] = [clean(t, 60) for t in field["options"]]
                for button in form["buttons"]:
                    button["label"] = clean(button["label"], 80)
            # Presence is a hint, not proof an authentication/assessment gate is mandatory.
            structure["manual_gate_hints"] = [
                name
                for name, pattern in {
                    "authentication": r"sign in|log in|login|magic link",
                    "captcha": r"captcha|verify you are human|access denied|just a moment",
                    "otp": r"one.time (?:password|code)|verification code",
                    "assessment": r"assessment|interview|practical (?:exercise|task)",
                    "personal_declaration": r"consent|privacy notice|certify|work authorization",
                }.items()
                if re.search(pattern, text, re.I)
            ]
            structure["listing_text_present"] = bool(re.search(r"intern|engineering", text, re.I))
            structure["listing_cues"] = [
                clean(line, 120)
                for line in text.splitlines()
                if re.search(
                    r"India|Jaipur|remote|hybrid|Bangalore|Hyderabad|stipend|paid|week|month|"
                    r"2027|2028|Python|pursuing|graduate|\bMB\b|\bPDF\b",
                    line,
                    re.I,
                )
                and line.strip()
            ][:8]
            structure["text_characters"] = len(text)
            structure["blocked_resource_types"] = sorted(set(blocked))
            structure["cookies_retained"] = 0
            structure["remote_browser_requests"] = 0
            structure["document_sha256"] = hashlib.sha256(body).hexdigest()
            structure["observed_at"] = datetime.now(UTC).isoformat()
            structure["dynamic_behavior"] = "unobserved"
            context.close()
            return structure
        finally:
            browser.close()


def run_batch(journal, transport=fetch, inspector=inspect_html, *, watchdog=False):
    batch = Batch(journal)
    for index, url in enumerate(URLS, 1):
        result = {"id": f"P{index:02}", "url": url, "status": "not_inspected"}
        timer = threading.Timer(60, lambda: os._exit(92)) if watchdog else None
        if timer:
            timer.daemon = True
            timer.start()
        try:
            batch.begin(url)
            status, body, _ = batch.get(policy_url(url), transport)
            need(status in {200, 404}, "robots_http_" + str(status))
            permit, interval = robots_policy(body, url) if status == 200 else (True, 10)
            result["robots"] = "allowed" if status == 200 and permit else "absent_or_denied"
            need(permit, "robots_disallowed")
            status, body, _ = batch.get(url, transport, interval)
            result["document_status"] = status
            need(status == 200, "document_http_" + str(status))
            result["structure"] = inspector(url, body, min(15, batch.remaining()))
            result["status"] = "static_inspected"
        except Exception as exc:
            result["status"] = "blocked_or_unavailable"
            result["reason"] = (
                str(exc) if isinstance(exc, InspectionBlocked) else type(exc).__name__
            )
        finally:
            if timer:
                timer.cancel()
        batch.data["results"].append(result)
        batch.save()
    batch.data["status"] = "completed_no_replay"
    batch.data["duration_seconds"] = round(batch.clock() - batch.started, 2)
    batch.data["completed_at"] = datetime.now(UTC).isoformat()
    batch.save()
    return batch.data
