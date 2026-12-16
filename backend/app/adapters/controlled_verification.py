"""Two independent, approved, one-use read budgets. No browser or credential access."""

import hashlib
import json
import os
import re
import socket
import threading
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from app.adapters.base import SourceError
from app.adapters.registry import AdapterRegistry
from app.browser.inspection import MAX_BYTES, ROOT, PinnedHTTPS, public_addresses, robots_policy
from app.core.config import SourceConfig

API = (
    "https://api.lever.co/v0/postings/drivetrain?mode=json&skip=0&limit=100",
    "https://api.lever.co/v0/postings/drivetrain?mode=json&skip=100&limit=100",
    "https://api.lever.co/v0/postings/drivetrain?mode=json&skip=200&limit=100",
    "https://api.ashbyhq.com/posting-api/job-board/sarvam?includeCompensation=true",
)
INVENTORY = (
    "https://www.theinterviews.ai/robots.txt",
    "https://www.theinterviews.ai/careers/ai-engineering-intern-voice-agents-india",
    "https://salesforce.wd12.myworkdayjobs.com/robots.txt",
    "https://salesforce.wd12.myworkdayjobs.com/en-US/External_Career_Site/job/"
    "India---Bangalore/Summer-2027-Intern---Software-Engineer_JR337715",
)
MANIFESTS = {
    "api": ROOT / "config/discovery_smoke_proposal.json",
    "inventory": ROOT / "config/dynamic_inventory_proposal.json",
}


def need(condition, code):
    if not condition:
        raise SourceError(code)


def request_once(url, timeout):
    """Pinned TLS, bounded body, identity encoding, no redirects/cookies/proxy or retry."""
    need(url in (*API, *INVENTORY) and 0 < timeout <= 45, "unapproved_request")
    start = time.monotonic()
    parts = urlsplit(url)
    address = public_addresses(parts.hostname, min(5, timeout))[0]
    remaining = timeout - (time.monotonic() - start)
    need(remaining > 0, "request_deadline")
    connection = PinnedHTTPS(parts.hostname, address, remaining)

    def stop():
        if connection.sock:
            try:
                connection.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        connection.close()

    timer = threading.Timer(remaining, stop)
    timer.daemon = True
    timer.start()
    try:
        kind = (
            "application/json"
            if url in API
            else ("text/plain" if parts.path == "/robots.txt" else "text/html")
        )
        connection.request(
            "GET",
            parts.path + ("?" + parts.query if parts.query else ""),
            headers={
                "User-Agent": "CareerPilotStaticInspection/1.0",
                "Accept": kind,
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )
        response = connection.getresponse()
        if response.status != 200:
            return response.status, b"", ""
        need(response.getheader("Content-Encoding", "identity") == "identity", "encoded_body")
        length = response.getheader("Content-Length")
        need(length is None or (length.isdigit() and int(length) <= MAX_BYTES), "response_size")
        content_type = response.getheader("Content-Type", "").split(";")[0].lower()
        need(content_type == kind, "unexpected_content_type")
        chunks, size = [], 0
        while True:
            need(time.monotonic() - start < timeout, "request_deadline")
            block = response.read1(min(65536, MAX_BYTES + 1 - size))
            if not block:
                break
            size += len(block)
            need(size <= MAX_BYTES, "response_size")
            chunks.append(block)
        return response.status, b"".join(chunks), content_type
    finally:
        timer.cancel()
        stop()


class ReadBudget:
    def __init__(self, kind, path, *, clock=time.monotonic, sleep=time.sleep):
        need(kind in MANIFESTS, "unknown_proposal")
        self.kind, self.path, self.clock, self.sleep = kind, Path(path), clock, sleep
        self.allowed = API if kind == "api" else INVENTORY
        self.started, self.last = clock(), {}
        self.source_started = {}
        self.completed_page_sizes = {}
        self.data = {
            "proposal": kind,
            "status": "running",
            "requests": [],
            "results": [],
            "approved_scope": "Explicit user approval of both exact proposals",
            "started_at": datetime.now(UTC).isoformat(),
            "manifest_sha256": hashlib.sha256(MANIFESTS[kind].read_bytes()).hexdigest(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("x", encoding="utf-8") as f:
            json.dump(self.data, f)
            f.flush()
            os.fsync(f.fileno())

    def save(self):
        temp = self.path.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(self.path)

    def get(self, url, transport=request_once, *, interval=None):
        need(url in self.allowed, "outside_proposal_allowlist")
        need(len(self.data["requests"]) < 4, "proposal_request_budget")
        need(not any(r["url"] == url for r in self.data["requests"]), "duplicate_request_refused")
        if self.kind == "api" and url in API[1:3]:
            previous = API[API.index(url) - 1]
            need(self.completed_page_sizes.get(previous) == 100, "pagination_not_authorized")
        host = urlsplit(url).hostname
        self.source_started.setdefault(host, self.clock())
        interval = max(interval or 0, 2 if self.kind == "api" else 10)
        wait = max(0, self.last.get(host, -100000) + interval - self.clock())
        while wait:
            need(self.clock() - self.started + wait < 120, "batch_deadline")
            self.sleep(wait)
            wait = max(0, self.last[host] + interval - self.clock())
        remaining = 120 - (self.clock() - self.started)
        if self.kind == "api":
            remaining = min(remaining, 60 - (self.clock() - self.source_started[host]))
        need(remaining > 0, "source_or_batch_deadline")
        record = {
            "url": url,
            "method": "GET",
            "at": datetime.now(UTC).isoformat(),
            "status": "intent",
            "bytes": 0,
        }
        self.data["requests"].append(record)
        self.last[host] = self.clock()
        self.save()  # Uncertain network attempts remain counted; journal is never reset.
        status, body, content_type = transport(
            url, min(10 if self.kind == "api" else 45, remaining)
        )
        need(len(body) <= MAX_BYTES, "response_size")
        record.update(status=status, bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        self.save()
        return status, body, content_type

    def finish(self):
        self.data["status"] = "completed_no_replay"
        self.data["elapsed_seconds"] = round(self.clock() - self.started, 3)
        self.data["completed_at"] = datetime.now(UTC).isoformat()
        self.save()


def safe_reference(base, value):
    if (
        not isinstance(value, str)
        or len(value) > 2000
        or "\\" in value
        or re.search(r"[\x00-\x20\x7f]", value)
    ):
        return None
    try:
        url = urlsplit(urljoin(base, value))
        if url.scheme != "https" or not url.hostname or url.username or url.port not in {None, 443}:
            return None
        if not re.fullmatch(r"[a-zA-Z0-9.-]+", url.hostname):
            return None
        # No query-bearing URL is published without review; even innocuous keys may carry PII.
        if (
            url.query
            or url.fragment
            or "@" in url.path
            or re.search(r"token|session|signature|auth|credential|secret", url.path, re.I)
        ):
            return None
        return url.geturl()
    except ValueError:
        return None


class ResourceInventory(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.resources, self.inline = base, {}, []
        self.script = False
        self.suppressed = 0
        self.inline_scripts = 0
        self.unresolved_loaders = 0

    def record(self, value, role, method=None):
        url = safe_reference(self.base, value)
        if not url:
            self.suppressed += 1
            return
        key = (url, role)
        need(len(self.resources) < 500 or key in self.resources, "inventory_resource_limit")
        optional = bool(
            re.search(r"analytics|tagmanager|doubleclick|facebook|hotjar|bugsnag", url, re.I)
        )
        self.resources[key] = {
            "url": url,
            "host": urlsplit(url).hostname,
            "role": role,
            "observed_method": method,
            "fetched": False,
            "sha256": None,
            "necessity": "exclude_optional_telemetry"
            if optional
            else "candidate_unverified"
            if role in {"script", "modulepreload"}
            else "unverified",
            "execution_authorized": False,
        }

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self.script = True
            self.inline = []
            if attrs.get("src"):
                self.record(attrs["src"], "script", "GET")
        elif tag == "link" and attrs.get("href"):
            rel = attrs.get("rel", "").lower()
            if rel in {"preload", "modulepreload", "stylesheet"}:
                self.record(attrs["href"], rel, "GET")
        elif tag == "iframe" and attrs.get("src"):
            self.record(attrs["src"], "iframe_not_allowed", "GET")

    def handle_data(self, data):
        if self.script:
            need(sum(len(s) for s in self.inline) + len(data) <= MAX_BYTES, "inline_script_limit")
            self.inline.append(data)

    def handle_endtag(self, tag):
        if tag != "script" or not self.script:
            return
        self.script = False
        code = "".join(self.inline)
        self.inline = []
        if not code.strip():
            return
        self.inline_scripts += 1
        # Inspect literals only; never evaluate JS, concatenate or unescape bundles.
        for _quote, value in re.findall(
            r"""(["'])(https://[^"'\s<>]+|/(?:api|wday)/[^"'\s<>]+)\1""", code
        ):
            self.record(value, "inline_literal_reference_unverified")
        if re.search(r"createElement|\.src\s*=|fetch\(|XMLHttpRequest|import\(", code):
            self.unresolved_loaders += 1

    def report(self):
        return {
            "document_url": self.base,
            "resources": list(self.resources.values()),
            "inline_script_count": self.inline_scripts,
            "unresolved_loader_count": self.unresolved_loaders,
            "suppressed_sensitive_or_unsupported_references": self.suppressed,
            "scripts_downloaded": 0,
            "scripts_executed": 0,
            "browser_sessions": 0,
            "runtime_data_dependencies": "unknown_without_separate_approval",
        }


def api_smoke(journal, transport=request_once):
    budget = ReadBudget("api", journal)
    budget.data["policy_review"] = {
        "basis": "Retained official Lever Postings API and Ashby public posting documentation",
        "lever": "Public published postings documented as available to third-party readers",
        "ashby": "Documented public board GET; current company/API access still unverified",
        "limitation": (
            "No fresh robots or terms URLs allowed; no comprehensive current terms certification"
        ),
        "previously_denied_sources": "excluded; no bypass or substitute permitted",
    }
    budget.save()

    def bridge(request):
        need(request.method == "GET", "method_not_allowed")
        url = str(request.url)
        status, body, kind = budget.get(url, transport)
        if status == 200:
            payload = json.loads(body)
            if url in API[:3]:
                need(isinstance(payload, list), "invalid_lever_payload")
                budget.completed_page_sizes[url] = len(payload)
        return httpx.Response(status, content=body, headers={"Content-Type": kind} if kind else {})

    with httpx.Client(transport=httpx.MockTransport(bridge), trust_env=False) as client:
        registry = AdapterRegistry(None, client)
        for provider, board, company in [
            ("lever", "drivetrain", "Drivetrain"),
            ("ashby", "sarvam", "Sarvam"),
        ]:
            source = SourceConfig(
                id="approved-smoke-" + board,
                adapter=provider,
                board=board,
                company=company,
                mode="live",
                live_enabled=True,
                provenance="Exact one-use user-approved API smoke, not activation",
                max_requests=3 if provider == "lever" else 1,
                min_interval_seconds=2,
            )
            try:
                result = registry.fetch(source)
                budget.data["results"].append(
                    {
                        "provider": provider,
                        "status": "normalized",
                        "received": result.received,
                        "skipped": result.skipped,
                        "evidence": result.evidence,
                        "jobs": [j.model_dump(mode="json") for j in result.jobs],
                    }
                )
            except Exception as exc:
                budget.data["results"].append(
                    {
                        "provider": provider,
                        "status": "stopped",
                        "reason": str(exc) if isinstance(exc, SourceError) else type(exc).__name__,
                    }
                )
                break  # A denial or failure consumes no fallback/extra source requests.
            budget.save()
    budget.finish()


def inventory(journal, transport=request_once):
    budget = ReadBudget("inventory", journal)
    for policy, document in zip(INVENTORY[::2], INVENTORY[1::2], strict=True):
        result = {"document_url": document}
        try:
            status, body, _ = budget.get(policy, transport)
            need(status in {200, 404}, "policy_http_" + str(status))
            permit, interval = robots_policy(body, document) if status == 200 else (True, 10)
            result["policy"] = (
                "allowed_by_observed_robots" if status == 200 and permit else "absent_or_denied"
            )
            need(permit, "robots_disallowed")
            status, body, _ = budget.get(document, transport, interval=interval)
            need(status == 200, "document_http_" + str(status))
            text = body.decode("utf-8", errors="replace")
            # Stop on recognizable access-challenge document titles, not mere form references.
            need(
                not re.search(
                    r"<title[^>]*>\s*(?:access denied|just a moment|sign in)", text, re.I
                ),
                "access_challenge",
            )
            parser = ResourceInventory(document)
            parser.feed(text)
            result.update(
                status="inventoried",
                inventory=parser.report(),
                document_sha256=hashlib.sha256(body).hexdigest(),
            )
            budget.data["results"].append(result)
            budget.save()
        except Exception as exc:
            result.update(
                status="stopped",
                reason=str(exc) if isinstance(exc, SourceError) else type(exc).__name__,
            )
            budget.data["results"].append(result)
            break
    budget.finish()
