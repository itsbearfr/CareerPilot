"""Additive internal identity; never rewrites legacy keys, URLs or approved hashes."""

from dataclasses import dataclass

from app.applications.domain import digest
from app.matching.discovery_review import canonical_url


def legacy_key(job):
    return digest({"company": job["company"].casefold(), "url": job["application_url"]})


def provider_key(job):
    """Exact storage tuple, including the fixture boundary; no fuzzy merging."""
    return job.source, job.board, job.external_id, job.is_fixture


@dataclass(frozen=True)
class OpportunityIdentity:
    canonical_id: str
    source: str | None
    board: str | None
    external_id: str | None
    is_fixture: bool | None
    database_id: str | int | None
    application_url: str
    canonical_url: str | None
    legacy_key: str
    aliases: tuple[str, ...]


def canonical_id(job: dict) -> str:
    """Stable ranking identity without URL expansion or alias construction."""
    source, board, external = (job.get(k) for k in ("source", "board", "external_id"))
    fixture = job.get("is_fixture")
    url = job["application_url"]
    # Missing fixture classification is unknown, never implicitly a production record.
    basis = {"provider": [source, board, external], "fixture": fixture}
    if not all((source, board, external)):
        basis.update(url=url, company=job["company"].casefold(), title=job.get("title"))
    return "opportunity:v1:" + digest(basis)


def identify(job: dict) -> OpportunityIdentity:
    source, board, external = (job.get(k) for k in ("source", "board", "external_id"))
    fixture = job.get("is_fixture")
    url = job["application_url"]
    try:
        canonical = canonical_url(url)
    except (ValueError, TypeError):
        canonical = None
    legacy = legacy_key(job)
    aliases = [legacy, url]
    if canonical and canonical != url:
        aliases.append(canonical)
    if job.get("id") is not None:
        aliases.append("database:" + str(job["id"]))
    return OpportunityIdentity(
        canonical_id(job),
        source,
        board,
        external,
        fixture,
        job.get("id"),
        url,
        canonical,
        legacy,
        tuple(aliases),
    )


def resolve_reference(rows: list[dict], reference: str) -> list[dict]:
    """Return all exact alias matches; ambiguity never selects or merges a vacancy."""
    matches = []
    for row in rows:
        identity = identify(row)
        if reference in (identity.canonical_id, *identity.aliases):
            matches.append(row)
    return matches
