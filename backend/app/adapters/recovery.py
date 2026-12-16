"""Independent, one-use public discovery recovery. No browser or credential surface."""

import hashlib
import ipaddress
import json
import os
import re
import socket
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.adapters.base import SourceError
from app.adapters.registry import AdapterRegistry
from app.browser.inspection import MAX_BYTES, ROOT, PinnedHTTPS, public_addresses
from app.core.config import SourceConfig

MANIFEST = ROOT / "config/discovery_recovery_proposal.json"
APPROVED_HASH = "52439bdac9c6330d733d363335953da07eb1f41c4dca61c2529415561b9971b5"
URLS = {
    "lever": (
        "https://api.lever.co/v0/postings/drivetrain?mode=json&skip=0&limit=25",
        "https://api.lever.co/v0/postings/drivetrain?mode=json&skip=25&limit=25",
    ),
    "ashby": ("https://api.ashbyhq.com/posting-api/job-board/sarvam?includeCompensation=true",),
}


def need(condition, code):
    if not condition:
        raise SourceError(code)


class Journal:
    def __init__(self, provider, path, *, clock=time.monotonic, sleep=time.sleep):
        need(provider in URLS, "provider_not_approved")
        need(hashlib.sha256(MANIFEST.read_bytes()).hexdigest() == APPROVED_HASH, "manifest_changed")
        self.provider, self.path, self.clock, self.sleep = provider, Path(path), clock, sleep
        self.started, self.last, self.last_count = clock(), None, None
        self.data = {
            "provider": provider,
            "status": "running",
            "requests": [],
            "started_at": datetime.now(UTC).isoformat(),
            "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
            "policy_review": "Retained official public API documentation; no fresh policy fetch",
            "coverage": "unknown",
            "closure_inferred_from_absence": False,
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

    def get(self, url, transport):
        need(url in URLS[self.provider], "url_not_approved")
        requests = self.data["requests"]
        need(len(requests) < len(URLS[self.provider]), "request_budget")
        need(not any(r["url"] == url for r in requests), "replay_refused")
        need(url == URLS[self.provider][len(requests)], "request_order")
        if len(requests):
            need(self.last_count == 25, "pagination_condition")
        wait = max(0, self.last + 2 - self.clock()) if self.last is not None else 0
        need(self.clock() - self.started + wait < 60, "source_deadline")
        if wait:
            self.sleep(wait)
        record = {
            "url": url,
            "method": "GET",
            "phase": "intent",
            "status": None,
            "bytes": 0,
            "at": datetime.now(UTC).isoformat(),
        }
        requests.append(record)
        self.last = self.clock()
        self.save()
        status, body, headers = transport(
            url, min(10, 60 - (self.clock() - self.started)), record, self.save
        )
        need(len(body) <= MAX_BYTES, "response_size")
        record.update(status=status, bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        self.save()
        if status == 200 and self.provider == "lever":
            payload = json.loads(body)
            need(isinstance(payload, list), "invalid_lever_payload")
            self.last_count = len(payload)
        return status, body, headers


def fetch(url, timeout, record, save):
    need(any(url in items for items in URLS.values()) and 0 < timeout <= 10, "unapproved_request")
    return bounded_fetch(url, timeout, record, save, {"application/json"})


def bounded_fetch(url, timeout, record, save, content_types):
    """Credential-free pinned GET. Callers must first enforce their exact approved URL journal."""
    need(0 < timeout <= 30, "invalid_timeout")
    start = time.monotonic()
    parts = urlsplit(url)
    need(
        parts.scheme == "https"
        and not parts.username
        and not parts.password
        and parts.port in {None, 443}
        and not parts.fragment,
        "invalid_destination",
    )
    conn = timer = None

    def phase(name):
        record["phase"] = name
        record.setdefault("phase_started_seconds", {})[name] = round(time.monotonic() - start, 4)
        save()

    def remaining():
        value = timeout - (time.monotonic() - start)
        need(value > 0, "request_deadline")
        return value

    try:
        phase("dns")
        address = public_addresses(parts.hostname, min(5, remaining()))[0]
        record["address_family"] = "IPv" + str(ipaddress.ip_address(address).version)
        phase("connection_setup")

        class MeasuredTLS(PinnedHTTPS):
            raw = None

            def connect(self):
                phase("connect")
                self.raw = socket.create_connection((self.address, 443), remaining())
                try:
                    phase("tls")
                    self.raw.settimeout(remaining())
                    self.sock = self._context.wrap_socket(self.raw, server_hostname=self.host)
                except BaseException:
                    self.raw.close()
                    raise

        conn = MeasuredTLS(parts.hostname, address, remaining())

        def close():
            active = conn.sock or conn.raw
            if active:
                try:
                    active.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            conn.close()

        timer = threading.Timer(remaining(), close)
        timer.daemon = True
        timer.start()
        conn.request(
            "GET",
            parts.path + ("?" + parts.query if parts.query else ""),
            headers={
                "User-Agent": "CareerPilotStaticInspection/1.0",
                "Accept": ", ".join(sorted(content_types)),
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )
        phase("headers")
        response = conn.getresponse()
        record["status"] = response.status
        retry = response.getheader("Retry-After", "")
        record["retry_after"] = retry[:100] if re.fullmatch(r"[\w ,:+-]{1,100}", retry) else None
        save()  # Retain confirmed status even if body consumption fails later.
        if response.status != 200:
            return response.status, b"", {"Retry-After": record["retry_after"] or ""}
        need(response.getheader("Content-Encoding", "identity") == "identity", "encoded_body")
        kind = response.getheader("Content-Type", "").split(";")[0].lower()
        need(kind in content_types, "unexpected_content_type")
        length = response.getheader("Content-Length")
        need(length is None or (length.isdigit() and int(length) <= MAX_BYTES), "response_size")
        phase("body")
        body = bytearray()
        while True:
            remaining()
            block = response.read1(min(65536, MAX_BYTES + 1 - len(body)))
            if not block:
                break
            body.extend(block)
            record["bytes"] = len(body)
            save()
            need(len(body) <= MAX_BYTES, "response_size")
        phase("complete")
        return 200, bytes(body), {"Content-Type": kind}
    except Exception as exc:
        record["stop_reason"] = str(exc) if isinstance(exc, SourceError) else type(exc).__name__
        raise
    finally:
        record["elapsed_seconds"] = round(time.monotonic() - start, 4)
        save()
        if timer:
            timer.cancel()
        if conn:
            conn.close()


def run_provider(provider, path, transport=fetch):
    journal = Journal(provider, path)

    def bridge(request):
        need(request.method == "GET", "method_not_allowed")
        status, body, headers = journal.get(str(request.url), transport)
        return httpx.Response(status, content=body, headers=headers)

    board, company = ("drivetrain", "Drivetrain") if provider == "lever" else ("sarvam", "Sarvam")
    try:
        with httpx.Client(transport=httpx.MockTransport(bridge), trust_env=False) as client:
            source = SourceConfig(
                id="recovery-" + board,
                adapter=provider,
                board=board,
                company=company,
                mode="live",
                live_enabled=True,
                provenance="Exact one-use recovery approval, not source activation",
                max_requests=len(URLS[provider]),
                page_size=25,
                min_interval_seconds=2,
            )
            result = AdapterRegistry(None, client).fetch(source)
        journal.data.update(
            status="normalized_no_replay",
            received=result.received,
            skipped=result.skipped,
            evidence=result.evidence,
            jobs=[j.model_dump(mode="json") for j in result.jobs],
            coverage=result.evidence.get("coverage", "unknown"),
        )
    except Exception as exc:
        journal.data.update(
            status="stopped_no_replay",
            reason=str(exc) if isinstance(exc, SourceError) else type(exc).__name__,
            evidence=getattr(exc, "evidence", {}),
        )
    journal.data["elapsed_seconds"] = round(journal.clock() - journal.started, 3)
    journal.save()
    return journal.data
