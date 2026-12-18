"""Bounded public discovery and read-only matching projected into the existing dashboard."""

import json
import threading
from copy import deepcopy
from datetime import UTC, datetime
from itertools import zip_longest
from pathlib import Path

from fastapi import HTTPException

from app.adapters.standing import discover_product
from app.applications.domain import ApplicationError
from app.applications.planning_budget import completed
from app.campaigns.company_discovery import project_companies
from app.core.config import Settings
from app.opportunities import discovery as opportunity_discovery
from app.repositories.planning import state
from app.schemas import NormalizedJob

ROOT = Path(__file__).resolve().parents[3]


def evaluation_key(raw, profile):
    return opportunity_discovery.evaluation_key(raw, profile)


def project(job, profile):
    return opportunity_discovery.project(job, profile)


def project_batch(s, report, profile, cached=()):
    """Retain completed evaluations when the daily ceiling stops a larger source batch."""
    new = []
    existing = {j.get("evaluation_cache_key"): j for j in cached if j.get("evaluation_cache_key")}
    # Interleave independent sources so a large aggregator cannot starve remote/other boards.
    groups = [[(r, j) for j in r.get("jobs", [])] for r in report["results"]]
    for group in zip_longest(*groups):
        for item in group:
            if item is None:
                continue
            result, raw = item
            key = evaluation_key(raw, profile)
            if key in existing:
                previous = deepcopy(existing[key])
                previous["observed_at"] = raw["discovered_at"]
                new.append(previous)
                result["evaluations_reused"] = result.get("evaluations_reused", 0) + 2
                continue
            job = NormalizedJob.model_validate(raw)
            try:
                with s.begin_nested():
                    for track in ("summer_2027", "six_month_remote"):
                        completed(s, "eligibility", key + ":" + track, key)
                    projected = project(job, profile)
                    if "application_url" in projected:
                        projected["evaluation_cache_key"] = key
                    new.append(projected)
                    result["evaluations_new"] = result.get("evaluations_new", 0) + 2
            except (ValueError, ApplicationError) as exc:
                result.setdefault("evaluation_gaps", []).append(type(exc).__name__)
    return new


def install(app, sessions, profile):
    mutex = threading.Lock()
    directory = ROOT / "private/product_discovery"
    overlay = directory / "catalog.json"

    def merge(rows):
        combined = {j["application_url"]: j for j in app.state.catalog}
        combined.update({j["application_url"]: j for j in rows})
        app.state.catalog = list(combined.values())

    if app.state.public_discovery_enabled and overlay.exists():
        merge(json.loads(overlay.read_text("utf-8")))

    @app.post("/api/product/discover")
    def refresh():
        if not app.state.public_discovery_enabled:
            raise HTTPException(409, "public_discovery_disabled_in_this_workspace")
        if not profile.get("candidate"):
            raise HTTPException(409, "verified_profile_required")
        if not mutex.acquire(blocking=False):
            raise HTTPException(409, "discovery_already_running")
        try:
            # Durable start/cooldown survives process loss. Never blindly replay an interrupted run.
            with sessions.begin() as s:
                row = state(s)
                data = deepcopy(row.data)
                if (
                    data.get("discovery_started_at")
                    and (
                        datetime.now(UTC) - datetime.fromisoformat(data["discovery_started_at"])
                    ).total_seconds()
                    < 900
                ):
                    raise HTTPException(409, "public_discovery_cooldown_15_minutes")
                data["discovery_started_at"] = datetime.now(UTC).isoformat()
                data["discovery_status"] = "running"
                row.data, row.version = data, row.version + 1
            settings = Settings(
                _env_file=None,
                database_url=sessions.kw["bind"].url.render_as_string(hide_password=False),
                discovery_api_key="product-public-read-only-no-api-secret-0000",
                source_config=ROOT / "config/product_discovery_sources.json",
                request_attempts=1,
            )
            from app.core.config import SourceFile

            with sessions.begin() as s:
                stored = state(s).data.get("discovery_sources")
            sources = (
                SourceFile.model_validate(stored).sources
                if stored
                else list(settings.sources().values())
            )
            report = discover_product(sessions, settings, sources, directory)
            with sessions.begin() as s:
                new = project_batch(s, report, profile, app.state.catalog)
                row = state(s)
                data = deepcopy(row.data)
                data["discovery_status"] = "complete"
                data["company_prospects"], company_report = project_companies(
                    data.get("company_prospects", []), report
                )
                data["company_prospect_projection"] = {"run_id": report["id"], **company_report}
                data["discovery_report"] = {k: v for k, v in report.items() if k != "requests"}
                # Keep large external descriptions in the source catalog, not duplicated UI state.
                for r in data["discovery_report"]["results"]:
                    r.pop("jobs", None)
                row.data, row.version = data, row.version + 1
            existing = json.loads(overlay.read_text("utf-8")) if overlay.exists() else []
            indexed = {j["application_url"]: j for j in existing}
            indexed.update({j["application_url"]: j for j in new})
            temporary = overlay.with_suffix(".tmp")
            temporary.write_text(json.dumps(list(indexed.values()), indent=2), "utf-8")
            temporary.replace(overlay)
            merge(new)
            return {
                "run_id": report["id"],
                "requests": len(report["requests"]),
                "evaluated": sum(r.get("evaluations_new", 0) for r in report["results"]),
                "evaluations_reused": sum(
                    r.get("evaluations_reused", 0) for r in report["results"]
                ),
                "projected_listings": len(new),
                "company_prospects": company_report,
                "results": data["discovery_report"]["results"],
                "submitted": 0,
            }
        finally:
            mutex.release()

    app.state.discovery_refresh = refresh
