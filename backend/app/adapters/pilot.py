"""One-use approved 12-company pilot; no production configuration or browser access."""

import hashlib
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.adapters.base import SourceError
from app.adapters.greenhouse import PlainText, normalize
from app.adapters.recovery import bounded_fetch, need
from app.adapters.registry import AdapterRegistry
from app.browser.inspection import ROOT, robots_policy
from app.core.config import SourceConfig

MANIFEST = ROOT / "config/multi_company_discovery_pilot_proposal.json"
APPROVED_HASH = "ddff997f58c26545d6a6ac9773dc5147db4f3e989910e90e5e1f7982634c25be"


class Pilot:
    def __init__(self, path, *, clock=time.monotonic, sleep=time.sleep):
        need(hashlib.sha256(MANIFEST.read_bytes()).hexdigest() == APPROVED_HASH, "manifest_changed")
        self.config = json.loads(MANIFEST.read_text())
        self.path, self.clock, self.sleep = Path(path), clock, sleep
        self.started, self.last = clock(), {}
        self.data = {
            "manifest_sha256": APPROVED_HASH,
            "started_at": datetime.now(UTC).isoformat(),
            "requests": [],
            "sources": [],
            "status": "running",
            "closure_inferred": False,
            "production_enabled": False,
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

    def get(self, source, url, transport, *, first_count=None, policy=None):
        need(source in self.config["sources"] and url in source["urls"], "url_not_approved")
        requests = self.data["requests"]
        need(len(requests) < 19, "request_budget")
        need(not any(r["url"] == url for r in requests), "replay_refused")
        prior = [r for r in requests if r["company"] == source["company"]]
        need(len(prior) < source["maximum_gets"], "source_budget")
        need(url == source["urls"][len(prior)], "request_order")
        api = source["adapter"] != "official_html_read_only"
        delay = 2 if api else 10
        if prior:
            if source["adapter"] == "lever":
                need(prior[0]["status"] == 200 and first_count == 25, "pagination_condition")
            else:
                need(policy is not None and policy[0], "policy_not_permitted")
                delay = max(delay, policy[1])
        host = urlsplit(url).hostname
        wait = max(0, self.last.get(host, -1000) + delay - self.clock())
        remaining = 600 - (self.clock() - self.started) - wait
        need(remaining > 0, "batch_deadline")
        need(sum(r["bytes"] for r in requests) < 38 * 1024 * 1024, "total_bytes")
        if wait:
            self.sleep(wait)
        record = {
            "company": source["company"],
            "url": url,
            "method": "GET",
            "status": None,
            "bytes": 0,
            "phase": "intent",
            "at": datetime.now(UTC).isoformat(),
        }
        requests.append(record)
        self.last[host] = self.clock()
        self.save()  # Crash consumes intent. Never replay.
        types = {"application/json"} if api else {"text/plain", "text/html"}
        status, body, headers = transport(
            url, min(10 if api else 30, remaining), record, self.save, types
        )
        need(len(body) <= 2 * 1024 * 1024, "response_size")
        record.update(status=status, bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        self.save()
        return status, body, headers

    def run(self, transport=bounded_fetch):
        for source in self.config["sources"]:
            result = {
                "company": source["company"],
                "adapter": source["adapter"],
                "coverage": "unknown",
                "jobs": [],
                "closed_inferred": False,
            }
            self.data["sources"].append(result)
            try:
                if source["adapter"] == "official_html_read_only":
                    status, body, _ = self.get(source, source["urls"][0], transport)
                    if status == 404:
                        policy = (True, 10)
                    else:
                        need(status == 200, "policy_access_unknown_or_denied")
                        need(b"<html" not in body.lower(), "policy_html_ambiguous")
                        policy = robots_policy(body, source["urls"][1])
                    result["policy_allowed"], result["policy_delay"] = policy
                    status, body, _ = self.get(source, source["urls"][1], transport, policy=policy)
                    need(status == 200, f"document_http_{status}")
                    parser = PlainText()
                    parser.feed(body.decode("utf-8", errors="strict"))
                    result.update(
                        status="document_observed",
                        coverage="single_document_only",
                        url=source["urls"][1],
                        text=" ".join(parser.parts),
                    )
                else:
                    config = SourceConfig(
                        id="pilot-" + source["board"],
                        adapter=source["adapter"],
                        board=source["board"],
                        company=source["company"],
                        mode="live",
                        live_enabled=True,
                        provenance="Exact approved one-use pilot",
                        max_requests=source["maximum_gets"],
                        page_size=25,
                        min_interval_seconds=2,
                    )
                    if source["adapter"] == "greenhouse":
                        status, body, _ = self.get(source, source["urls"][0], transport)
                        need(status == 200, f"api_http_{status}")
                        payload = json.loads(body)
                        for item in payload.get("jobs", []):
                            item.pop("content", None)  # Metadata scope never infers requirements.
                        fetched = normalize(payload, config)
                        result["coverage"] = "metadata_only"
                    else:
                        count = None

                        def bridge(request, source=source):
                            nonlocal count
                            need(request.method == "GET", "method_not_allowed")
                            status, body, headers = self.get(
                                source, str(request.url), transport, first_count=count
                            )
                            if status == 200:
                                value = json.loads(body)
                                need(isinstance(value, list), "invalid_lever_payload")
                                count = len(value)
                            return httpx.Response(status, content=body, headers=headers)

                        with httpx.Client(
                            transport=httpx.MockTransport(bridge), trust_env=False
                        ) as c:
                            fetched = AdapterRegistry(None, c).fetch(config)
                        result["coverage"] = fetched.evidence.get("coverage", "unknown")
                        result["evidence"] = fetched.evidence
                    result.update(
                        status="normalized",
                        received=fetched.received,
                        skipped=fetched.skipped,
                        jobs=[j.model_dump(mode="json") for j in fetched.jobs],
                    )
            except Exception as exc:
                result.update(
                    status="stopped_no_retry",
                    reason=str(exc) if isinstance(exc, SourceError) else type(exc).__name__,
                )
            self.save()
        self.data.update(
            status="completed_no_replay", elapsed_seconds=round(self.clock() - self.started, 3)
        )
        self.save()
        return self.data
