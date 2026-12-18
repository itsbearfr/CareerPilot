"""Project observed discovery records into the existing company registry; no send authority."""

from copy import deepcopy
from datetime import datetime
from urllib.parse import urlsplit

from app.applications.domain import digest
from app.campaigns.prospects import normalized_company
from app.opportunities.projections import relevant

HOSTS = {
    "greenhouse": {"boards.greenhouse.io", "job-boards.greenhouse.io"},
    "lever": {"jobs.lever.co", "jobs.eu.lever.co"},
    "ashby": {"jobs.ashbyhq.com"},
    "freehire": {"freehire.me", "www.freehire.me"},
}


def project_companies(previous, report):
    """Idempotent observed-company leads, independent of the daily matching quota.

    Stronger manual company facts are never replaced by job-location/provider hints.
    FreeHire is a permitted discovery provider, not proof of original employer identity.
    """
    result = deepcopy(previous)
    indexed = {normalized_company(p.get("name", "")): p for p in result}
    added, updated, providers = set(), set(), set()
    for source in report.get("results", []):
        if source.get("status") != "succeeded":
            continue
        for job in source.get("jobs", []):
            provider = job.get("source")
            if provider not in HOSTS or job.get("is_fixture") is not False or not relevant(job):
                continue
            name = job.get("company", "").strip()
            if not name or len(name) > 200 or any(ord(c) < 32 for c in name):
                continue
            url = str(job.get("application_url", ""))
            try:
                p = urlsplit(url)
                at = datetime.fromisoformat(job["discovered_at"].replace("Z", "+00:00"))
                safe = (
                    p.scheme == "https"
                    and p.hostname in HOSTS[provider]
                    and p.port in {None, 443}
                    and not p.username
                    and not p.password
                    and not p.fragment
                    and at.tzinfo is not None
                )
            except (KeyError, TypeError, ValueError):
                continue
            if not safe or not job.get("board") or not job.get("external_id"):
                continue
            key = normalized_company(name)
            external = provider == "freehire" or bool(
                job.get("source_metadata", {}).get("aggregator")
            )
            evidence_id = digest([provider, job["board"], job["external_id"]])
            evidence = {
                "provider": provider,
                "source_id": source.get("source"),
                "board": job["board"],
                "external_id": job["external_id"],
                "source_url": url,
                "source_sha256": digest(job),
                "observed_at": at.isoformat(),
                "title": job["title"],
                "job_location": job.get("location"),
                "location_is_company_headquarters": False,
                "original_employer_verification_required": external,
                "provenance": "provider_only_research_lead"
                if external
                else "official_employer_board",
            }
            if key not in indexed:
                item = {
                    "name": name,
                    "company_key": key,
                    "location": None,
                    "official_website": None,
                    "product": None,
                    "startup": None,
                    "funding_stage": None,
                    "contact_verified": False,
                    "execution_ready": False,
                    "source_url": url,
                    "observed_at": at.isoformat(),
                    "source_provenance": evidence["provenance"],
                    "original_employer_verification_required": external,
                    "vacancy_status": "Provider research lead; original employer vacancy unverified"
                    if external
                    else "Relevant internship observed on official employer board",
                    "execution_limitation": (
                        "Company research only; eligibility, current portal route, "
                        "candidate facts, consent, duplicates and authority "
                        "require independent checks"
                    ),
                    "discovery_evidence": {},
                }
                result.append(item)
                indexed[key] = item
                added.add(key)
            item = indexed[key]
            records = dict(item.get("discovery_evidence", {}))
            old = records.get(evidence_id, {})
            evidence["first_observed_at"] = old.get("first_observed_at", evidence["observed_at"])
            if old != evidence:
                records[evidence_id] = evidence
                item["discovery_evidence"] = records
                if key not in added:
                    updated.add(key)
            providers.add(provider)
    return result, {
        "added": len(added),
        "updated": len(updated),
        "total": len(result),
        "providers": sorted(providers),
        "contact_clearances": 0,
        "submission_clearances": 0,
    }
