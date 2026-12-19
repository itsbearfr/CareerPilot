# Technical debt from the measured baseline

## Phase 1 disposition

Opportunity projection/query ownership and relevance filtering are extracted into
`app.opportunities`; pure reads no longer import dashboard modules. The legacy planning
model/accessor now lives in `repositories.planning` without changing its broad JSON lock.
Provider identity and legacy aliases are explicit, and 48 captured JavaScript query cases
anchor centralized filters. Campaign admission, application policy and strict matching
retain named, intentionally different interpretations rather than a new generic score.

Remaining debt includes the singleton JSON/version coupling, full-catalogue projection per
read, row-by-row ingestion, bounded legacy UI coverage, unmarked DB tests and image extras.
Moving browser filtering to the server adds request work, measured in the Phase 1 report.
Workspace startup now synchronizes alerts before reading planning state, avoiding an
immediate stale-query reload. Legitimate later concurrent changes retain bounded read recovery.
An interleaved profile also found 500 existing static-route JSON reads per 500-row projection;
any future snapshot/cache optimization must retain current route evidence and dispatch checks.
Existing malformed chat input `observed_at: null` raises AttributeError; missing/invalid
string timestamps retain their prior unverified-freshness behavior. Fixing null tolerance
or the legacy discovery availability-provenance mutation requires separate compatibility
work; neither was silently changed during extraction. The historical findings below remain
the baseline rationale, with extraction-related ownership portions addressed in Phase 1.

Priorities are implementation order, not authority to activate anything.

| Priority | Finding and supporting source | Consequence | Owning phase / safe treatment |
| --- | --- | --- | --- |
| P0 | execution/approval/uncertainty state spans application, budget and outreach ledgers | a careless extraction could duplicate a consequential action | all phases: reuse existing executors, hashes, locks, STOP and holds; keep these out of the first extraction |
| P1 | product imports across assistant, discovery and campaigns; `PlanningState` is shared | read-only features depend on UI-owned modules and broad locks | Phase 1: extract opportunity read projection first, adapters preserve output shapes |
| P1 | provider tuple, URL, company/URL hash and UUID identities coexist | aliases and cache references can break saved items and history | Phase 1: additive identity object with legacy aliases; no ID rewrite/backfill |
| P1 | strict matching, investigation, application policy and campaign readiness use different semantics | a generic score risks silently granting authority or excluding unknowns | Phase 1/5: name outputs separately and characterize each caller |
| P1 | browser-side filters, chat lexical ranking and product preparation checks diverge | user sees different result sets for superficially similar requests | Phase 1 preserve characterized differences; Phase 5 introduces separately versioned search semantics |
| P1 | test modules import each other's fixtures; 113 database-dependent cases lack integration markers | a nominal unit run may skip or unexpectedly need PostgreSQL; subset order matters | Phase 12 or separately scoped harness improvement: fixture ownership and dependency tagging; do not conceal baseline failures |
| P1 | shared test database and directory assumptions | parallel pytest processes can corrupt fixture assumptions; fresh clean runs need schema and output directories | Phase 0 runner validates isolated owner/purpose; serialize suites; document prerequisites |
| P1 | Docker intelligence lock omits assistant extras (`pypdf`, `python-docx`, `reportlab`) | document tooling in product/hosted images is not proven by the successful uv install | later packaging validation: synchronize optional image requirements in its own change, test image locally before activation |
| P2 | one `PlanningState("operator")` JSON stores chats/documents/reports/preferences/contact windows | lock contention, growing payloads, no tenant isolation or fine-grained ownership | Phase 2/6/13A: incremental relational ownership, one writer, resumable backfill; retain unknown fields |
| P2 | discovery fetch and row-by-row upsert occur inside source transaction | network duration holds a transaction; repeated updates issue per-row SQL | Phase 4/9 after benchmark: bounded fetch/ingestion boundary, prove lock and audit semantics |
| P2 | `LiveCatalog` bounded at 3,000; product API returns whole projection | large lists increase Python copying, response size and client work | Phase 1/3/4: additive paginated reads, preserve legacy array response |
| P2 | `Workspace.chat` mixes context, commands, retrieval, provider gating and persistence | difficult isolated testing and extension | Phase 6: bounded orchestrator over existing deterministic commands, not a new sender |
| P2 | static portal routes and historical public-source examples | source compatibility can drift; source presence does not establish live readiness | Phase 4: provenance/freshness and explicitly permitted verification |
| P2 | hard-coded tracks, role regexes and profile-specific fields | onboarding arbitrary candidates/tracks is incomplete | Phase 2/5: versioned tracks and preferences, keep old identifiers |
| P2 | startup/worker paths depend on private folders and Windows process ownership | clean/local and prepared Linux behavior differ | Phase 9/14: configurable paths and platform-specific tests; no deployment claim now |
| P2 | canonical head 0005 versus older 0004 comments and SQL bundle | developers can choose the wrong migration boundary | documentation clarifies ownership now; do not rewrite historical SQL hashes |
| P2 | few UI browser journeys, Node rendering covers only selected functions | no broad keyboard/accessibility/mobile guarantee | Phase 3/14: extend genuine browser coverage with synthetic fixtures |
| P2 | small author-labeled AI evaluation and missing distributed model assets | no defensible ranking-quality improvement claim | Phase 12: retain held-out labels, compare shared fixtures, report absent model evaluation |
| P3 | no CI workflow in current tracked tree | developer checks rely on manual orchestration | Phase 12: equivalent locked local/CI matrix; no live keys/providers |
| P3 | no general job queue, calendar sync, multi-user ownership or modern frontend | later product roadmap needs incremental services | owning phases only; do not add empty scaffolding in Phase 1 |

The baseline preserves conservative holds even when they reduce throughput. Performance
work must not release uncertain reservations, shorten authority checks or turn a feature
flag into consent. Baseline test failures and environmental limitations are recorded in
[regression results](REGRESSION_BASELINE.md), separately from this design-debt list.

## Phase 2 reassessment

Per-listing portal file reads and the long planning lock during formatting are
resolved. Large overview responses, repeated policy projection, row-wise ingestion
and host-dependent browser tail latency remain. The [measurements](PHASE_2_PERFORMANCE.md)
do not establish production capacity.

Local profiles have one operator, bounded per-profile snapshots and complete history
reads. Large histories will require pagination and a retention policy. The file store
and SQL transaction cannot commit atomically. A failed write can leave an unreferenced
private hash file. Never remove such files without checking all references. Legacy
source drift needs human review. The importer compares CV identities and hashes
without validating old file contents. Keep backups and live migrations out of the demo.

Extraction is a heading and line heuristic. Source text needs review, especially
multi-column layouts. No OCR, repository verification, company enrichment, exchange
conversion or inferred cross-border permission. Employer metadata rarely covers all
new preference fields. Unavailable signals stay unscored until the planned ranking
phase. Full accessibility, browsers beyond local Chromium and real providers remain
unverified.

## Phase 3H follow-up

- Projection and grouping remain linear in catalogue size. Measure durable PostgreSQL, cold storage, multiple sessions and representative data before adding indexes, precomputed summaries or additional caches.
- Single-operator simulation cannot establish multi-user isolation. Maintain scope checks on every API, including derived search results, conversations and document reads. Validate account switching before any hosted use.
- Existing conversation retention is shared across threads. There is no streaming or cancellation contract for an accepted turn. Keep typed-chat consent distinct from public research and local evidence.
- The calendar stores supported event kinds from today without a reliable free-text-to-application link. Assisted application reporting has no authority to produce submission evidence. Reconciliation and provider operations remain in the original workflows.
- Evaluate screen readers, real mobile software keyboards, forced colors, durable databases and larger multilingual data. Review the upstream Starlette TestClient deprecation with the next controlled dependency update.
- The ignored test harness is specific to this Windows machine. The tracked standard launcher requires the provisioned disposable service. Keep large screenshots, synthetic clusters and browser binaries outside publication.
