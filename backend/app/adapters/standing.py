"""Standing public-read authorization: bounded, pinned GETs and existing provider adapters."""

import hashlib
import json
import os
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from types import FunctionType
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import httpx
from sqlalchemy import select

from app.adapters.base import SourceError
from app.adapters.duplicates import duplicate_reviews
from app.adapters.registry import AdapterRegistry
from app.browser import passive
from app.browser.inspection import robots_policy
from app.models import DiscoveryRun, Job
from app.opportunities.projections import relevant
from app.repositories.jobs import JobRepository


def urls_for(source):
    if source.adapter in {"freehire", "github_tracker"}:
        from app.adapters.aggregators import urls

        return urls(source)
    if source.adapter == "greenhouse":
        return [f"https://boards-api.greenhouse.io/v1/boards/{source.board}/jobs?content=true"]
    if source.adapter == "ashby":
        return [
            f"https://api.ashbyhq.com/posting-api/job-board/{source.board}?includeCompensation=true"
        ]
    host = "api.eu.lever.co" if source.region == "eu" else "api.lever.co"
    return [
        f"https://{host}/v0/postings/{source.board}?"
        + urlencode({"mode": "json", "skip": i * source.page_size, "limit": source.page_size})
        for i in range(source.max_requests)
    ]


class PublicRun:
    def __init__(
        self,
        directory,
        sources,
        *,
        fetch=None,
        clock=time.monotonic,
        sleep=time.sleep,
        authority="final_product_standing_public_read",
        min_interval=3,
        max_bytes=2097152,
        journal_root=None,
        strict_policy=False,
    ):
        self.strict_policy = strict_policy
        self.min_interval = max(3, min_interval)
        self.clock, self.sleep, self.start = clock, sleep, clock()
        self.allowed = {url for source in sources for url in urls_for(source)}
        self.timeouts = {
            url: min(15, source.timeout_seconds) for source in sources for url in urls_for(source)
        }
        self.sizes = {
            url: source.max_response_bytes for source in sources for url in urls_for(source)
        }
        self.policies = {"https://" + urlsplit(u).netloc + "/robots.txt" for u in self.allowed}
        self.block_path = Path(directory) / "access_blocks.json"
        try:
            self.blocks = json.loads(self.block_path.read_text("utf-8"))
        except FileNotFoundError:
            self.blocks = {}
        except ValueError:
            raise OSError("invalid_denial_record") from None
        if not isinstance(self.blocks, dict):
            raise OSError("invalid_denial_record")
        self.counts, self.last, self.policy, self.denied = Counter(), {}, {}, set()
        self.data = {
            "id": str(uuid4()),
            "authority": authority,
            "started_at": datetime.now(UTC).isoformat(),
            "limit": 150,
            "per_host_limit": 20,
            "sources": [s.model_dump() for s in sources],
            "requests": [],
            "results": [],
        }
        self.path = Path(directory) / self.data["id"] / "journal.json"
        if journal_root is not None:
            # Short file under the same private owner. Keep access_blocks at its old path.
            self.path = Path(journal_root) / (self.data["id"] + ".json")
            if os.name == "nt" and (
                max(len(str(self.path)), len(str(self.block_path))) >= 260
                or len(str(self.block_path.parent)) >= 248
            ):
                raise OSError("journal_path_too_long")
            if (
                self.block_path.with_suffix(".tmp").exists()
                or self.block_path.with_suffix(".tmp").is_symlink()
            ):
                raise OSError("incomplete_denial_record")
            self.block_path.parent.mkdir(parents=True, exist_ok=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        namespace = dict(vars(passive))
        namespace.update(
            URLS=tuple(self.allowed | self.policies),
            ROLES={
                u: "policy" if u in self.policies else "json" for u in self.allowed | self.policies
            },
            MIME={**passive.MIME, "json": {"application/json"}},
            MAX_BYTES=min(2097152, max_bytes),
        )
        self.fetch = fetch or FunctionType(passive.fetch.__code__, namespace)
        self.save()

    def save(self):
        temp = self.path.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, default=str)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(self.path)

    def get(self, url, interval=3):
        host = urlsplit(url).netloc
        if url not in self.allowed | self.policies or url in self.denied or url in self.blocks:
            raise SourceError("unapproved_or_blocked_public_source")
        if (
            len(self.data["requests"]) >= min(self.data["limit"], 150)
            or self.counts[host] >= min(20, self.data["per_host_limit"])
            or self.clock() - self.start > 600
        ):
            raise SourceError("public_run_budget_exhausted")
        delay = max(0, self.last.get(host, -1e10) + max(self.min_interval, interval) - self.clock())
        if self.clock() - self.start + delay + 15 > 600:
            raise SourceError("public_run_deadline")
        self.sleep(delay)
        self.last[host] = self.clock()
        self.counts[host] += 1
        rec = {"url": url, "method": "GET", "status": "intent"}
        self.data["requests"].append(rec)
        self.save()
        try:
            body, mime = self.fetch(url, self.timeouts.get(url, 10))
            if len(body) > self.sizes.get(url, 2097152):
                raise SourceError("public_response_limit")
            rec.update(status=200, bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
            return body, mime
        except Exception as exc:
            self.denied.add(url)
            rec.update(status="failed", reason=type(exc).__name__)
            if str(exc) in {"http_401", "http_403", "http_451"}:
                rec["access_denial"] = str(exc)
                self.block(url, str(exc))
            raise SourceError("public_read_failed_policy_or_network") from None
        finally:
            self.save()

    def block(self, url, reason):
        self.blocks[url] = {"reason": reason, "at": datetime.now(UTC).isoformat()}
        temporary = self.block_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.blocks, indent=2), "utf-8")
        temporary.replace(self.block_path)

    def handle(self, request):
        url = str(request.url)
        if (
            request.method != "GET"
            or url not in self.allowed
            or request.content
            or url in self.blocks
        ):
            raise SourceError("public_get_only")
        host = urlsplit(url).netloc
        if host not in self.policy:
            self.policy[host] = self.get("https://" + host + "/robots.txt")[0]
        if self.strict_policy:
            self.last[host] = self.clock()
            try:
                permitted, interval = robots_policy(self.policy[host], url, require_rules=True)
            except (ValueError, UnicodeError, passive.InspectionBlocked):
                raise SourceError("policy_inconclusive") from None
        else:
            permitted, interval = robots_policy(self.policy[host], url)
        if not permitted:
            self.block(url, "robots_disallowed")
            raise SourceError("robots_disallowed")
        body, mime = self.get(url, interval)
        return httpx.Response(200, content=body, headers={"content-type": mime})


def discover_product(sessions, settings, sources, directory, *, fetch=None, sleep=time.sleep):
    """Ingest relevant listings only; preserve independent provider failures and absent facts."""
    run = PublicRun(directory, sources, fetch=fetch, sleep=sleep)
    with httpx.Client(
        transport=httpx.MockTransport(run.handle), trust_env=False, follow_redirects=False
    ) as client:
        registry = AdapterRegistry(settings, client)
        for source in sources:
            if source.mode == "live" and not source.live_enabled:
                run.data["results"].append(
                    {
                        "source": source.id,
                        "status": "inactive",
                        "reason": "live_source_disabled",
                        "closure_inferred": False,
                    }
                )
                run.save()
                continue
            started = datetime.now(UTC)
            try:
                batch = registry.fetch(source)
                selected = [j for j in batch.jobs if relevant({"title": j.title})]
                with sessions.begin() as s:
                    repo = JobRepository(s)
                    before = set(
                        s.scalars(
                            select(Job.external_id).where(
                                Job.source == source.adapter,
                                Job.board == source.board,
                                Job.is_fixture.is_(False),
                            )
                        )
                    )
                    inserted, updated = repo.upsert(selected)
                    counts = {
                        "received": batch.received,
                        "relevant": len(selected),
                        "inserted": inserted,
                        "updated": updated,
                        "source_evidence": batch.evidence,
                        "duplicate_reviews": duplicate_reviews(s, selected),
                        "not_seen_in_current_snapshot": sorted(
                            before - {j.external_id for j in selected}
                        ),
                        "absence_is_not_closure": True,
                        "source_url_allowlist": urls_for(source),
                    }
                    s.add(
                        DiscoveryRun(
                            id=str(uuid4()),
                            source_id=source.id,
                            mode="live",
                            status="succeeded",
                            started_at=started,
                            finished_at=datetime.now(UTC),
                            counts=counts,
                        )
                    )
                run.data["results"].append(
                    {
                        "source": source.id,
                        "status": "succeeded",
                        **counts,
                        "jobs": [j.model_dump(mode="json") for j in selected],
                    }
                )
            except Exception as exc:
                code = str(exc) if isinstance(exc, SourceError) else type(exc).__name__
                with sessions.begin() as s:
                    s.add(
                        DiscoveryRun(
                            id=str(uuid4()),
                            source_id=source.id,
                            mode="live",
                            status="failed",
                            started_at=started,
                            finished_at=datetime.now(UTC),
                            counts={},
                            error_code=code[:64],
                        )
                    )
                run.data["results"].append(
                    {
                        "source": source.id,
                        "status": "failed",
                        "reason": code,
                        "closure_inferred": False,
                    }
                )
            run.save()
    run.data["elapsed_seconds"] = round(run.clock() - run.start, 2)
    run.data["status"] = "complete"
    run.save()
    return run.data
