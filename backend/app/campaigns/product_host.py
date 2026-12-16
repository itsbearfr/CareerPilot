"""Bind campaign progression to existing product/discovery and execution components.

The host is constructed only by a trusted local operator after campaign activation.
No default host, credential reader, schedule, or external action is installed by import.
"""

from copy import deepcopy
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import select

from app.applications import assisted
from app.applications.domain import digest
from app.browser.campaign import run
from app.campaigns.authorization import ApplicationScope, require, validate_application
from app.campaigns.cycle import Services, tick
from app.campaigns.execution import admit, publish_results
from app.campaigns.store import authority
from app.dashboard.product import jobs, state
from app.models import Application


def services(
    app,
    sessions,
    budget_id,
    *,
    approved_facts,
    assets,
    adapters,
    asset_loader,
    outreach,
    monitor,
    refresh=False,
    track="summer_2027",
    local_documents=None,
    consent_texts=None,
):
    """No guessed fields: hashes bind the operator's approved fact/asset projection.

    Shared profile, canonical package/history/duplicate tables and existing public
    discovery refresh are reused. Templates may be rendered before this binding.
    """
    with sessions.begin() as s:
        manifest, fence = authority(s, budget_id, "discover", datetime.now(UTC))
    require(track in {"summer_2027", "six_month_remote"}, "unsupported_campaign_track")
    require(
        all(manifest.answer_hashes.get(k) == digest(v) for k, v in approved_facts.items()),
        "unapproved_host_facts",
    )

    def discover():
        if refresh:
            app.state.discovery_refresh()  # Existing rate limits, source evidence and ingestion.
        return [
            {**j, "track": track, "evidence_sha256": digest(j)}
            for j in jobs(app.state.catalog)
            if j["relevant"]
        ]

    def evaluate(job):
        require(
            not job.get("original_employer_verification_required"),
            "original_employer_verification_required",
        )
        matching = next((m for m in job.get("matching", []) if m["track"] == track), None)
        require(matching is not None, "eligibility_evidence_missing")
        decision = matching["application_policy"]
        route = job.get("portal_route", {}).get("route")
        require(
            route
            not in {
                "hold_uncertain",
                "restricted_skip",
                "manual_or_supported_route",
                "manual_assistance",
            },
            "portal_requires_intervention",
        )
        return {
            **decision,
            "score": matching.get("alignment_score", 0),
            "eligibility": "ineligible" if decision["hard_conflicts"] else "eligible",
        }

    def prepare(job, decision):
        now = datetime.now(UTC)
        with sessions.begin() as s:
            active, _ = authority(s, budget_id, "prepare", now, fence)
            require(not decision["execution_blockers"], "mandatory_execution_information_missing")
            family = job.get("resume_family")
            asset = assets.get(family)
            require(
                asset and asset.get("sha256") == active.resume_hashes.get(family),
                "verified_matching_resume_unavailable",
            )
            parsed = urlsplit(job["application_url"])
            declarations = (consent_texts or {}).get(parsed.scheme + "://" + parsed.netloc, [])
            # Employer omissions alone do not fail eligibility. Unknown candidate facts
            # never enter this projection; unsupported required questions stop the browser.
            package = {
                "kind": "real_opportunity_local_preparation"
                if manifest.mode == "production"
                else "synthetic_demo",
                "job_key": job["key"],
                "company": job["company"],
                "title": job["title"],
                "url": job["application_url"],
                "track": track,
                "owner": "careerpilot",
                "execution_route": "campaign",
                "resume": deepcopy(asset),
                "answers": [
                    {
                        "key": k,
                        "text": v,
                        "requires_confirmation": False,
                        "source": "campaign_verified_fact",
                    }
                    for k, v in approved_facts.items()
                ],
                "blockers": [],
                "information_gaps": decision["information_gaps"],
                "candidate_snapshot_sha256": active.candidate_snapshot_sha256,
                "source_sha256": digest(job),
                "submission_authorized": False,
                "consents": declarations,
            }
            row = state(s)
            existing = next(
                (
                    p
                    for p in row.data.get("packages", [])
                    if p["job_key"] == job["key"] and p["track"] == track
                ),
                None,
            )
            package["input_hash"] = digest(package)
            if existing and existing.get("input_hash") == package["input_hash"]:
                package = existing
            else:
                package["version"] = existing.get("version", 0) + 1 if existing else 1
                package["package_hash"] = digest(package)
                data = deepcopy(row.data)
                if existing:
                    data.setdefault("package_history", []).append(existing)
                    data["packages"].remove(existing)
                data["packages"].append(package)
                row.data, row.version = data, row.version + 1
            result = assisted.prepare(
                s,
                package,
                "campaign-prepare:" + package["package_hash"],
                candidate_ref=active.candidate_ref,
                actor="careerpilot",
            )
            history = s.scalars(
                select(Application).where(
                    Application.candidate_ref == active.candidate_ref,
                    Application.company == job["company"],
                )
            ).all()
            clearance = digest(
                {
                    "coverage": "canonical_ledger_and_retained_history",
                    "legacy_external_unknown": True,
                    "records": [(a.id, a.status, a.version) for a in history],
                }
            )
            scope = ApplicationScope(
                candidate_ref=active.candidate_ref,
                candidate_snapshot_sha256=active.candidate_snapshot_sha256,
                availability_sha256=active.availability_sha256,
                role=job["title"],
                location=job.get("location") or "unconfirmed",
                url=job["application_url"],
                resume_family=family,
                resume_sha256=asset["sha256"],
                answers=approved_facts,
                eligibility="eligible",
                duplicate_clearance_sha256=clearance,
                declarations=declarations,
                duplicate_checked_at=now,
                package_sha256=package["package_hash"],
            )
            validate_application(active, scope, now)
            return {
                "application_id": result["application_id"],
                "scope": scope,
                "adapter_id": job.get("source"),
            }

    def apply(prepared):
        adapter = adapters.get(prepared["adapter_id"])
        require(adapter is not None, "adapter_configuration_required")
        key = admit(sessions, prepared["application_id"], budget_id, prepared["scope"])
        result = run(
            sessions,
            key,
            asset_loader=asset_loader,
            adapter=adapter,
            local_document=(local_documents or {}).get(prepared["scope"].url),
        )
        publish_results(sessions)
        return result

    return Services(
        discover,
        evaluate,
        prepare,
        apply,
        outreach,
        monitor,
        production=manifest.mode == "production",
    )


def install_routes(app, sessions, budget_id, service_factory):
    """Reuse authenticated product routing. Not called by the running review-only app.

    service_factory is fixed application code, never a request-supplied provider or URL.
    Repeating a scheduler request cannot create another canonical submission attempt.
    """
    from fastapi import HTTPException

    from app.campaigns.chat_outreach import install as install_chat_outreach

    install_chat_outreach(app, service_factory)

    @app.post("/api/workflows/autonomous-cycle")
    def run_once():
        try:
            host = service_factory()
            return (
                host.run_cycle() if hasattr(host, "run_cycle") else tick(sessions, budget_id, host)
            )
        except (ValueError, KeyError):
            raise HTTPException(409, "campaign_activation_or_readiness_required") from None
