"""Read-only facade over an injected catalogue snapshot, state and clock."""

from collections.abc import Callable
from datetime import UTC, datetime

from app.applications.domain import digest
from app.opportunities.identity import resolve_reference
from app.opportunities.projections import project_catalog
from app.opportunities.schemas import OpportunityQuery, QueryResult, SavedState
from app.opportunities.search import fresh, query_projected


class OpportunityService:
    def __init__(self, catalog: Callable[[], list[dict]], *, clock=None):
        self.catalog = catalog
        self.clock = clock or (lambda: datetime.now(UTC))

    def query(self, query: OpportunityQuery, state: SavedState | None = None) -> QueryResult:
        return query_projected(
            project_catalog(self.catalog()), query, state=state or SavedState(), now=self.clock()
        )

    def resolve(self, reference: str) -> list[dict]:
        return resolve_reference(project_catalog(self.catalog()), reference)


def campaign_opportunities(catalog, track):
    rows = OpportunityService(lambda: catalog).query(OpportunityQuery(view="campaign", track=track))
    return [{**j, "track": track, "evidence_sha256": digest(j)} for j in rows.items]


def conversation_choices(catalog, question, *, track=None):
    options = {"track": track} if track else {}
    return (
        OpportunityService(lambda: catalog)
        .query(OpportunityQuery(view="fallback", text=question, page_size=10, **options))
        .items
    )


def chat_opportunities(catalog, question, now, *, track=None):
    options = {"track": track} if track else {}
    rows = (
        OpportunityService(lambda: catalog, clock=lambda: now)
        .query(OpportunityQuery(view="chat", text=question, page_size=8, **options))
        .items
    )
    result = []
    for job in rows:
        recent = fresh(job, now)
        policies = [m.get("application_policy", {}) for m in job.get("matching", [])]
        gaps = sorted({str(g) for p in policies for g in p.get("information_gaps", [])})
        item = {
            k: job.get(k)
            for k in ("company", "title", "location", "application_url", "observed_at")
        }
        item.update(
            eligibility=job.get("eligibility", "unconfirmed"),
            requirements_to_check=gaps[:4],
            freshness="seen_within_24_hours" if recent else "recheck_required",
            application_route="Open employer page and apply yourself; no portal action performed",
            open_status="Recently listed; check employer page"
            if recent
            else "Current opening unverified",
        )
        result.append(item)
    return result
