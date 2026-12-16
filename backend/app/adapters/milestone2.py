"""Exact, one-use Milestone 2 public verification. No browser or credential access."""

import hashlib
import json
import os
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from app.adapters.base import SourceError
from app.adapters.recovery import bounded_fetch, need
from app.browser.inspection import ROOT, robots_policy

MANIFEST = ROOT / "config/milestone2_verification_proposal.json"
APPROVED_HASH = "11626afa76203bf45412757723786ca8fd48d64c0f36da31cc7e005c17f9c39f"


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields, self.forms, self.text = [], [], []
        self.hidden_depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in {"script", "style"}:
            self.hidden_depth += 1
        if tag == "form":
            self.forms.append({k: a.get(k) for k in ["method", "action"]})
        if tag in {"input", "select", "textarea", "button"}:
            self.fields.append(
                {
                    "tag": tag,
                    **{
                        k: a.get(k)
                        for k in [
                            "type",
                            "name",
                            "id",
                            "required",
                            "aria-required",
                            "accept",
                            "role",
                        ]
                    },
                    "native_required": "required" in a,
                }
            )

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden_depth = max(0, self.hidden_depth - 1)

    def handle_data(self, data):
        if not self.hidden_depth and data.strip():
            self.text.append(data.strip())


class Batch:
    def __init__(self, path, *, clock=time.monotonic, sleep=time.sleep):
        need(hashlib.sha256(MANIFEST.read_bytes()).hexdigest() == APPROVED_HASH, "manifest_changed")
        self.config = json.loads(MANIFEST.read_text())
        self.path, self.clock, self.sleep = Path(path), clock, sleep
        self.start, self.last, self.responses = clock(), {}, {}
        self.data = {
            "manifest_sha256": APPROVED_HASH,
            "started_at": datetime.now(UTC).isoformat(),
            "requests": [],
            "results": [],
            "status": "running",
            "live_enabled": False,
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

    def get(self, item, transport):
        need(item in self.config["requests"], "not_allowlisted")
        need(len(self.data["requests"]) < 17, "request_budget")
        need(not any(r["url"] == item["url"] for r in self.data["requests"]), "replay")
        api = "boards-api.greenhouse.io" == urlsplit(item["url"]).hostname
        delay = 2 if api else 10
        dependencies = item["depends_on"] or []
        if isinstance(dependencies, str):
            dependencies = [dependencies]
        for dep in dependencies:
            need(dep in self.responses, "dependency_unavailable")
            status, body = self.responses[dep]
            if dep == "G1":
                text = body.decode("utf-8", errors="strict")
                need(
                    status == 200
                    and "questions" in text
                    and "/v1/boards/{board_token}/jobs/{job_id}" in text,
                    "api_contract_unverified",
                )
            elif status != 404:
                need(status == 200 and b"<html" not in body.lower(), "policy_unavailable")
                allowed, spacing = robots_policy(body, item["url"])
                need(allowed, "policy_denied")
                delay = max(delay, spacing)
        host = urlsplit(item["url"]).hostname
        wait = max(0, self.last.get(host, -10000) + delay - self.clock())
        remaining = 600 - (self.clock() - self.start) - wait
        need(remaining > 0, "batch_deadline")
        need(sum(r["bytes"] for r in self.data["requests"]) < 35651584, "total_bytes")
        if wait:
            self.sleep(wait)
        row = {
            "id": item["id"],
            "url": item["url"],
            "method": "GET",
            "bytes": 0,
            "status": None,
            "phase": "intent",
            "at": datetime.now(UTC).isoformat(),
        }
        self.data["requests"].append(row)
        self.last[host] = self.clock()
        self.save()
        status, body, _ = transport(
            item["url"],
            min(10 if api else 30, remaining),
            row,
            self.save,
            {"text/html", "text/plain", "application/json"},
        )
        need(len(body) <= 2097152, "response_size")
        row.update(status=status, bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        self.save()
        need(status in {200, 404}, "access_or_http_failure")
        if status == 404:
            need(item["url"].endswith("/robots.txt"), "document_unavailable_not_closure")
        self.responses[item["id"]] = status, body
        (self.path.parent / (item["id"] + ".body")).write_bytes(body)
        return status, body

    def run(self, transport=bounded_fetch):
        for item in self.config["requests"]:
            result = {"id": item["id"], "url": item["url"], "closure_inferred": False}
            try:
                status, body = self.get(item, transport)
                result["status"] = status
                if not item["url"].endswith("robots.txt"):
                    if "boards-api.greenhouse.io" in item["url"]:
                        result["payload"] = json.loads(body)
                    else:
                        parser = Structure()
                        parser.feed(body.decode("utf-8", errors="strict"))
                        result.update(
                            text=" ".join(parser.text),
                            fields=parser.fields,
                            forms=parser.forms,
                            dynamic_verified=False,
                        )
            except Exception as e:
                result.update(
                    status="stopped_no_retry",
                    reason=str(e) if isinstance(e, SourceError) else type(e).__name__,
                )
            self.data["results"].append(result)
            self.save()
        self.data.update(status="completed_no_replay", elapsed_seconds=self.clock() - self.start)
        self.save()
        return self.data
