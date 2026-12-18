"""Bounded read-only catalog refresh; no crawling, evaluation charges or execution."""

import json
import re
import time
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from sqlalchemy import select

from app.applications.domain import digest
from app.models import Job
from app.opportunities.discovery import evaluation_key
from app.repositories.planning import PlanningState
from app.schemas import NormalizedJob


class LiveCatalog:
    def __init__(self, sessions, profile, overlay=None, *, clock=time.monotonic, ttl=30):
        self.sessions, self.profile = sessions, profile
        # The existing campaign projector added provenance to availability in memory.
        # Accept its exact legacy hash as well, without altering approved candidate facts.
        legacy = deepcopy(profile)
        snapshot = digest(profile)

        def provenance(value):
            if isinstance(value, dict):
                if (
                    value.get("status") == "verified"
                    and "value" in value
                    and not value.get("evidence")
                ):
                    value["evidence"] = [
                        {
                            "document_id": "approved-local-profile-projection",
                            "snapshot_sha256": snapshot,
                            "quote": json.dumps(value["value"])[:3000],
                        }
                    ]
                else:
                    for child in value.values():
                        provenance(child)
            elif isinstance(value, list):
                for child in value:
                    provenance(child)

        provenance(legacy.get("availability", {}))
        self.cache_profiles = [profile, legacy] if legacy != profile else [profile]
        self.overlay = Path(overlay) if overlay else None
        self.clock, self.ttl = clock, ttl
        self.lock = Lock()
        self.next_check = 0
        self.rows = []
        self.status = {"state": "not_checked", "checked_at": None}

    def snapshot(self):
        with self.lock:
            if self.clock() < self.next_check:
                return self.rows, deepcopy(self.status)
            self.next_check = self.clock() + self.ttl
            try:
                rows, status = self.read()
            except Exception:
                # Never turn a database outage into an empty, supposedly fresh catalog.
                self.status = {**self.status, "state": "unavailable", "retained_snapshot": True}
            else:
                self.rows, self.status = rows, status
            return self.rows, deepcopy(self.status)

    def read(self):
        projections = {}
        if self.overlay and self.overlay.is_file() and self.overlay.stat().st_size <= 32_000_000:
            try:
                projections = {
                    (p.get("source"), p.get("board"), p.get("external_id")): p
                    for p in json.loads(self.overlay.read_text("utf-8"))
                }
            except (ValueError, OSError, TypeError, AttributeError):
                projections = {}
        with self.sessions() as s:
            found = s.scalars(
                select(Job)
                .where(Job.is_fixture.is_(False))
                .order_by(Job.last_seen_at.desc(), Job.id.desc())
                .limit(3001)
            ).all()
            operator = s.get(PlanningState, "operator")
            state = operator.data if operator else {}
            # The original response preserves provider timestamp formatting used by its
            # evaluation hash; PostgreSQL correctly normalizes timezone offsets.
            observed = {}
            run_id = state.get("discovery_report", {}).get("id", "")
            if self.overlay and re.fullmatch(r"[a-f0-9-]{36}", run_id):
                journal = self.overlay.parent / run_id / "journal.json"
                if journal.is_file() and journal.stat().st_size <= 32_000_000:
                    try:
                        observed = {
                            (j["source"], j["board"], j["external_id"]): j
                            for result in json.loads(journal.read_text("utf-8"))["results"]
                            for j in result.get("jobs", [])
                        }
                    except (ValueError, OSError, TypeError, KeyError):
                        observed = {}
            rows = {}
            for job in found[:3000]:
                raw = {
                    name: getattr(job, name)
                    for name in NormalizedJob.model_fields
                    if name != "source_metadata"
                }
                cached = projections.get((job.source, job.board, job.external_id), {})
                raw["source_metadata"] = cached.get("source_metadata", {})
                normalized = NormalizedJob.model_validate(raw).model_dump(mode="json")
                row = {
                    **normalized,
                    "id": str(job.id),
                    "observed_at": job.last_seen_at.isoformat(),
                    "evaluation_pending": True,
                }
                cache_valid = any(
                    cached.get("evaluation_cache_key") == evaluation_key(normalized, profile)
                    for profile in self.cache_profiles
                )
                source = observed.get((job.source, job.board, job.external_id))
                if not cache_valid and source:
                    original = NormalizedJob.model_validate(source)
                    current = NormalizedJob.model_validate(raw)
                    unchanged = all(
                        getattr(original, k) == getattr(current, k)
                        for k in NormalizedJob.model_fields
                        if k not in {"discovered_at", "source_metadata"}
                    )
                    cache_valid = unchanged and any(
                        cached.get("evaluation_cache_key") == evaluation_key(source, profile)
                        for profile in self.cache_profiles
                    )
                if cache_valid:
                    row = {**deepcopy(cached), **row, "evaluation_pending": False}
                # One visible card per exact canonical URL; provider rows remain in PostgreSQL.
                rows.setdefault(job.application_url, row)
            return list(rows.values()), {
                "state": "database_read",
                "checked_at": datetime.now(UTC).isoformat(),
                "discovery_started_at": state.get("discovery_started_at"),
                "discovery_status": state.get("discovery_status", "unknown"),
                "limited_to_latest_3000": len(found) > 3000,
                "rows": len(rows),
                "refresh_seconds": 60,
                "read_only": True,
            }
