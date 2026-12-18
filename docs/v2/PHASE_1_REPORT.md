# Phase 1 implementation record

Selected scope: Phase 1 only, LOCAL. Starting branch `careerpilot-v2`, clean checkpoint
`1efa4fddb33960dfa46eadc1eedf26e8113da389`. Phase 1 completed locally on 2026-12-18.
Phase 0 regression/performance records remain historical and unchanged.

## Dependency map before extraction

- `dashboard.product` owns pure identity, relevance and opportunity projection alongside
  planning persistence, preparation, mutation and HTTP installation. Seventeen application
  modules import it, including assistant, campaign and source-adapter code.
- `assistant.intents` projects through product, then applies HTTPS/closure/location filters,
  lexical/freshness/score ranking and an eight-result envelope. The conversation fallback
  has a different ten-result lexical-only contract and retains closed/non-HTTPS entries.
- `assistant.catalog` imports dashboard evaluation hashes and planning models. It reads
  provider rows and overlays without charging evaluations; exact-URL display deduplication,
  original timestamp-format cache recovery and TTL/outage retention must survive.
- `dashboard.discovery.project` mixes a requirements/profile projection with its
  surrounding charged ingestion/refresh orchestration. Existing project/cache hashes
  and the historical availability-provenance behavior must remain compatible.
- Three JavaScript discover views duplicate track filters, saved/hidden interpretation,
  categorical pay/duration/work-mode filters and stable preparation/score ordering.
- Campaign discovery projects through product, preserves catalogue order and hashes the
  exact legacy row. Campaign evaluation interprets no hard conflict as eligible, with
  separate route, fact, grant and execution checks. This differs intentionally from the
  application's potentially-eligible and strict matching's uncertain results.

```mermaid
flowchart LR
  Sources[Source adapters] --> Product[Dashboard product rules and persistence]
  Assistant[Assistant search] --> Product
  Campaign[Campaign host] --> Product
  Catalog[Assistant catalogue] --> Discovery[Dashboard discovery projection]
  Catalog --> Product
  UI[Three JavaScript views] --> Duplicate[Repeated filters and eligibility overlays]
```

## Acceptance and protected boundaries

Capture fixed-clock legacy product/chat/campaign output and actual JavaScript filter order
before changing implementation. Preserve provider and legacy identities, unknown/conflict
distinctions, both tracks, aliases, saved/dismissed state, timestamps, portal holds and stable
tie order. New services may only read/project/query. Existing grants, exact hashes, budgets,
STOP, locks, outbox, contact windows, consent and uncertain holds keep their existing owners.
No schema/dependency/provider change, live activation or Phase 2 implementation is selected.

## Implemented dependency map

```mermaid
flowchart LR
  Browser[Existing product and workspace views] --> API[Authenticated typed read adapter]
  API --> Service[OpportunityService]
  Assistant[Chat and conversation fallback adapters] --> Service
  Campaign[Campaign discovery adapter] --> Service
  Product[Legacy product projection wrapper] --> Projection[Shared projection]
  Service --> Projection
  Service --> Query[Shared filters, ranking and saved-state interpretation]
  Query --> Identity[Provider identity and legacy aliases]
  Projection --> Policy[Existing matching policy and passive routing]
  Discovery[Charged discovery orchestrator] --> Project[Extracted evidence projection]
  Catalog[LiveCatalog compatibility import] --> SharedCatalog[Shared bounded catalogue reader]
  SharedCatalog --> Planning[Existing planning repository]
  Execution[Existing execution owners] --> Planning
```

Actual AST import inventory: imports of `dashboard.product` fell from **17 modules to 2**.
All **14 non-dashboard callers** have been removed from that dependency. The remaining
dashboard API installer and workflow mutation adapter intentionally retain it. The shared
domain imports no dashboard module, FastAPI or campaign host; a fresh-process test searches
without loading any of those packages or requiring running services.

The planning model/accessor moved to `repositories.planning`; AST comparison confirms all
four definitions (`ProductBase`, `PlanningState`, `initialize`, `state`) are unchanged.
The complete `LiveCatalog` class is AST-identical to its prior implementation. Ten other
modules have identical ASTs after excluding import statements, including contact verification,
campaign cycle, operational dispatch, monitoring and outreach stages. The domain still uses
existing matching, hashing, evidence schemas and passive routing; it is not a second policy
engine. The singleton planning JSON and its lock remain shared infrastructure.

## Services and file inventory

The change covers 19 new files and 33 modified files, including the release manifest.

| New files | Implemented responsibility |
| --- | --- |
| `backend/app/opportunities/__init__.py`, `identity.py` | Domain package; exact provider tuple, additive canonical ID, legacy/URL/database aliases, ambiguity-preserving lookup |
| `opportunities/schemas.py`, `search.py`, `service.py` | Typed queries/results/state; stable filtering/comparison/freshness; injected snapshot and clock; caller adapters |
| `opportunities/projections.py`, `discovery.py`, `catalog.py` | Existing product/eligibility/route projection; evidence-bound discovery projection and optional clock; bounded read-only catalogue |
| `backend/app/repositories/planning.py` | Unchanged SQLAlchemy model, disposable initializer, advisory lock and state defaults |
| `backend/app/dashboard/static/opportunity-query.js` | Latest-query-wins transport, visible errors and one bounded stale-read snapshot refresh |
| `backend/tests/fixtures/phase1_catalog.json`, `phase1_legacy.json` | 21 fictional records and frozen pre-extraction product/chat/campaign/JavaScript outputs |
| `backend/tests/test_opportunity_contracts.py`, `test_opportunity_service.py`, `test_opportunity_api.py`, `opportunity_query.cjs` | 91 new cases plus Node transport assertions |
| `docs/v2/PHASE_1_REPORT.md`, `PHASE_1_PERFORMANCE.md`, `PHASE_2_PLAN.md` | Implementation evidence, comparable performance and next-phase plan only |

Existing files changed are:

- `adapters/standing.py`; `assistant/api.py`, `catalog.py`, `intents.py`, `operations.py`,
  `retrieval.py`, `service.py`: use shared relevance/projection/query/state while preserving
  old import paths, conversation context, response wording and provider consent boundaries.
- `campaigns/chat_outreach.py`, `company_discovery.py`, `contact_verification.py`, `cycle.py`,
  `monitoring.py`, `operational.py`, `outreach_stages.py`, `product_host.py`: neutral repository
  imports and exact shared discovery/admission adapters; authority and dispatch remain local.
- `dashboard/product.py`, `discovery.py`, `workflows.py`; `repositories/jobs.py`: compatibility
  wrappers, typed read route, shared planning selection and exact duplicate storage tuple.
- `dashboard/static/product.html`, `product.js`, `workspace.html`, `workspace-ui.js`,
  `workspace.js`: shared server query transport instead of duplicated business filters;
  existing cards, controls, design, mutation preconditions and presentation remain.
- `scripts/v2_performance.py`: wait for completed asynchronous search; fixture scale,
  sample sizes and measured journey remain the same.
- `docs/v2/PROGRESS.md`, `CURRENT_ARCHITECTURE.md`, `COMPATIBILITY.md`, `API_CONTRACTS.md`,
  `FEATURE_MATRIX.md`, `TECHNICAL_DEBT.md`; `config/publication_allowlist.json` and the current
  `RELEASE_MANIFEST.json`: phase record, public boundary and integrity updates.

The original 75 test files, dependency locks, migration files, historical public-baseline
manifest and Phase 0 regression/performance/plan documents remain byte-identical.

## Preserved contracts and intentional differences

- Product projection still returns the exact legacy dictionary, including keys, provenance,
  timestamps, matching scores, reasons and route conflicts. No canonical ID is injected into
  a historical row or approved package hash. Stored provider keys and foreign references stay.
- Equal scores retain catalogue order. Product/workspace filter in the shared Python query;
  chat keeps HTTPS/open-role exclusions, lexical/freshness/score ranking and eight results.
  Conversation fallback keeps its distinct lexical-only, ten-result legacy contract.
  Campaign discovery retains catalogue order and hashes the exact original projected row.
- Confirmed/potential/unknown/ineligible results remain separate from preparation permission,
  readiness and execution authorization. Campaign admission's historical no-conflict
  `eligible` label is explicitly adapted; it does not clear application or route blockers.
- URL normalization produces aliases, never automatic cross-provider or same-company merges.
  Fixture, production and unknown fixture classification stay distinct. Ambiguous aliases
  return every candidate rather than choosing a role. Existing saved/dismissed keys resolve.
- `POST /api/product/opportunities/query` is an additive authenticated read adapter for the
  existing views. Existing API shapes and routes are unchanged. It performs no planning-state
  creation, write lock, evaluation charge or action. Page size is bounded to 1–200.
- Existing alert synchronization can advance the shared planning version. The browser may
  refresh the complete read snapshot once and repeat the read query. Mutation preconditions
  remain unchanged; external or uncertain actions are never retried by this helper.
  Workspace initialization synchronizes alerts before reading the complete snapshot, avoiding
  a guaranteed stale search immediately after loading. Actual browser tests require successful
  query responses throughout the normal search/save/hide/restore journey.
- No new runtime flag is introduced for this validated extraction within legacy interfaces.
  No `/api/v2` interface or new opt-in execution capability is exposed. Rollback is a unit
  code revert. New onboarding/frontend/ranking flags belong to their later selected phases.

## Verification record

Pre-refactor capture and characterization passed before extraction: **70 targeted cases**.
The fixture stores complete legacy product/chat envelopes and campaign evidence hashes,
plus **48 actual legacy JavaScript filter/order outputs** across the existing tracks.
The new cases cover identities/aliases, duplicate boundaries, filters, stable ties,
saved/hidden/restored state, missing terms, conflicts, timestamps/freshness, closed roles,
route holds, conversation ordinals, API/auth and both real local browser interfaces.

Intermediate targeted runs exposed an incorrect exception expectation, the shared-version conflict after alert synchronization,
and browser assertions racing query rendering. The fixes retain successful mutation-response
assertions and separately wait for successful query rendering. No baseline assertion was
removed or weakened. The first green API/browser rerun passed **6/6 in 9.12 seconds**.
Overlapping targeted counts are not added to full-suite totals.

The first complete run passed **1,824/1,824 in 560.01 seconds**, with zero failed, skipped,
deselected or error cases. XML test-identity comparison confirms that every one of the 1,733
Phase 0 cases ran, plus 91 new cases (57 contract, 28 service, 6 API/browser). All 91 new cases
then passed again in 9.88 seconds after review tightened browser pagination, removed repeated
identity computation and strengthened the bounded retry assertions. The locked Starlette/httpx
deprecation warning is identical to Phase 0; dependencies were not changed to suppress it.

The initial performance run exposed an avoidable stale-read reload during workspace startup.
The corrected alert/snapshot order passed all **6 API/browser cases in 8.61 seconds**, now
asserting that normal query responses are all 200 while retaining the explicit stale-version
409 API test. The second complete run passed **1,824 of 1,824 cases across 78 files
in 630.69 seconds**, with 0 failed, 0 errors, 0 skipped and 0 deselected. It retained all
1,733 original test identities. Both full runs used the Phase 0 runner with PostgreSQL 17.12
in an isolated Docker container. They cover the matching, campaign, outreach, database,
browser, publication, contact-window, consent and operating-day regressions.

After that full run, the benchmark exposed a race. A user navigating to Discover before the
initial query finished could be returned to Chat. The workspace now selects Chat before
loading. The browser integration test navigates while the first query is pending. It also
initializes the disposable planning schema before truncation so it can run independently.
The benchmark harness waits for both the initial render and the completed search.

Docker Desktop was offline on resumption. A connection attempt failed before test collection.
An offline Chromium check with intercepted synthetic responses passed at 390 and 1,440 pixels.
The final **91/91 targeted cases passed in 36.42 seconds** using the same guarded runner
and a fresh Windows PostgreSQL 17.12 cluster, including real API and database-backed Chromium
checks. This final focused run covers the late navigation fix. The two complete suite counts
and comparable timings predate that small change. Only workspace startup, its new test file
and benchmark readiness changed after the second full run.

The temporary Windows server ran only on loopback using signed EnterpriseDB binaries and
a disposable data directory. The cluster, runtime and download fragments were removed.
The earlier Docker database used tmpfs. Docker and its Linux distribution were stopped on
resumption. Container removal could not be verified without starting the engine. When it is
already available, inspect `cp-v2-phase1-postgres` and confirm both its ID prefix
`e43a5bba265a` and purpose label `careerpilot.purpose=phase1-disposable` before removing
that stopped test container. No operator services were started or restarted.

## Release and performance checks

Publication audit passed for **415 allowlisted files and 684 Git objects**, with no
credential-pattern findings or missing linked public documents. The current release manifest covers the same 415 files. Python syntax passes for **300 files**, JavaScript/CJS
syntax for **11 files**, Ruff passes, and both Node renderer/transport checks pass.
AST preservation and dependency checks passed. Desktop product and mobile workspace
screenshots were visually inspected using only synthetic fixtures. Broader accessibility,
live-provider behavior and Docker image packaging remain outside verified scope.

The 500-listing benchmark measured product API p50 of 127.619 ms (−3.3%), chat search
84.153 ms (+13.4%), desktop load/search 532.182 ms (+69.4%) and mobile 616.243 ms
(+110.0%). Browser SQL dropped from 35 to 23 after the startup fix, compared with 21
in Phase 0. Concurrent product reads remained slower (+34.9% batch median) with identical
SQL counts. The [performance comparison](PHASE_1_PERFORMANCE.md) includes every p95,
the failed harness attempt, both investigations and the unresolved concurrency risk.

## Remaining debt and rollback

The broad planning JSON/version/lock, row-by-row ingestion, full-catalogue projection,
static route data, hard-coded tracks and private deployment prerequisites remain. Explicit
null observation timestamps still raise the documented legacy chat error. The original
discovery projector can attach availability provenance to shared profile data; changing that
now would change cache hashes, so its exact behavior is retained and recorded for later work.
No new mutation of catalogue inputs is introduced by the read service. Performance costs
and their investigation are recorded in [PHASE_1_PERFORMANCE.md](PHASE_1_PERFORMANCE.md).

Rollback in a clean development checkout: identify the Phase 1 commit by its exact subject,
review `git show <phase-1-sha>`, and use `git revert <phase-1-sha>` as one unit. Re-run the
baseline tests on disposable infrastructure. Do not reset user changes, downgrade a database,
delete saved state, regenerate approved hashes, or restart a deployed host as part of rollback.
The previous code reads the same state/keys. There is no new schema, data backfill or flag.

The local checkpoint uses the subject
`phase 1: extract shared opportunity services and preserve legacy application contracts`.
Resolve its SHA with `git log -1 --format=%H --grep="^phase 1: extract shared opportunity services"`.
No push, merge or deployment is part of this checkpoint. The domain and compatibility
tests are ready to support a separately selected Phase 2. [The Phase 2 plan](PHASE_2_PLAN.md)
covers the proposed implementation order. No Phase 2 implementation has begun.
