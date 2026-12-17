# Phase 1 implementation plan — prepared, not executed

Phase 1 requires a new explicit selection. Its first slice is read-only opportunity
listing/search, using the actual product, chat and campaign callers. No execution service,
database migration, broker, frontend replacement or provider change belongs in that slice.

## Contract and ownership map

| Current owner | Logic to reuse/extract | Legacy adapter that stays |
| --- | --- | --- |
| `repositories.jobs` | provider identity and stored job reads | existing `/jobs` pagination and `JobResponse` |
| `dashboard.discovery` | `evaluation_key`, cached projection provenance and refresh state | existing `app.state.discovery_refresh`, evaluation reservations and source budgets |
| `dashboard.product` | `key`, `relevant`, `jobs` projection and route conflict overlay | `/api/product`, saved/dismissed/package keys; mutation/version behavior unchanged |
| `assistant.catalog` | read-only snapshot, TTL, stale cache behavior, exact URL display collapse | `LiveCatalog.snapshot`, 3,000-row limit and status envelope |
| `assistant.intents` | opportunity lexical score, HTTPS/closed/location/relevance filters and eight-result contract | existing conversation intent and `catalog_query` answer shape |
| `campaigns.product_host` | track-specific projection consumption | additional authority, route, fact and execution checks remain in host |
| static product/workspace JS | client display/filtering contracts | existing selectors, saved state, refresh and consent rendering |

Introduce a small Python opportunity read service in the existing backend service area,
with injected repository/snapshot/profile/clock. Define only the DTOs needed by this slice:
provider identity, legacy aliases, projection version, evidence freshness, match dimensions
and query/result envelope. Retain provider, board, external ID, fixture flag, URL and legacy
company/URL hash. Do not invent a global ID algorithm before comparing real fixture aliases.
An additive canonical ID must preserve every old reference rather than replacing it.

## Implementation order and acceptance

1. Reproduce Phase 0 and resolve required baseline/environment blockers separately.
   Snapshot `/jobs`, `/api/product`, assistant opportunities, campaign input and JS filters
   using the shared fixed-clock fixture. Expand it to duplicate aliases, stale provenance,
   unknown compensation, hard conflicts, closed roles and both tracks. Keep strict matching
   eligibility distinct from campaign execution readiness.
2. Extract the pure legacy product projection and identity adapter without changing outputs.
   Unit tests compare the entire legacy projection, including policy flags and input
   non-mutation. No database migration; preserve package/cache hashes and URL aliases.
3. Add an injectable stored read/snapshot interface using existing sessions and `LiveCatalog`.
   Characterize limit/order, fixture segregation, time offset normalization, stale provider
   evidence, query count and unavailable database behavior. Reads must not consume budgets.
4. Route product and chat through the shared projection. Keep caller-specific filtering
   explicitly configured; Phase 0's five product rows versus two chat rows is deliberate
   current behavior. Shared constraints should agree when truly equivalent. Do not claim
   the legacy lexical query already implements the full Phase 5 search specification.
5. Let the campaign host consume that same projection through an adapter. Do not move
   `authority`, admission, reservations, exact package checks or transport dispatch. Verify
   unchanged interventions for portal restrictions and missing required candidate facts.
6. If an additive `/api/v2/opportunities` endpoint is needed, expose it only behind a new
   default-off server flag, using the appropriate authentication for each host mode.
   Define stable error codes and pagination. Do not add a global middleware bypass.
   Legacy-only service extraction does not need a new public endpoint merely for scaffolding.
7. Run targeted search, identity, context, cache, API/auth, campaign-adapter and frontend
   rendering tests, then the complete available regression matrix on disposable services.
   Compare Phase 0 timings and SQL counts at the same synthetic scale. Record material
   changes rather than declaring broad improvement from one timing sample.
8. Review diff, compatibility, no external action paths, allowlist/manifest and rollback.
   Create a local checkpoint only after evidence is complete. Stop after selected Phase 1.

## Required regression set

`test_v2_baseline`, `test_api`, `test_postgres`, `test_product_dashboard`,
`test_discovery_cache`, `test_discovery_expansion`, `test_discovery_review`,
`test_workspace_live_catalog`, `test_conversation_context`, `test_workspace_chat_actions`,
`test_matching`, `test_application_policy_v2`, `test_campaign_product_host`,
`test_campaign_authorization`, `test_campaign_budgets`, `test_portal_routing`,
`test_independent_dashboard_ui`, `test_portfolio_release` and `workspace_language.cjs`.
Use full paths and respect DB/browser prerequisites. Add parity tests before moving logic.
Run both weekday/all-days and typed-chat consent regressions even though those services
should remain untouched; common projections and imports are coupling points.

## Data dependencies, flags and rollback

Reads depend on `jobs`, `discovery_runs` and retained `PlanningState` projections. Writes
to histories, grants, reservations, documents or source caches are outside the first slice.
Do not normalize the operator JSON or merge provider rows in Phase 1. Profile/cache versions
must be part of any read cache key; timestamps remain freshness evidence.

If introduced, an opportunity-service flag defaults off and selects only a read implementation.
It grants no crawl, model, send or submission permission. Test old/new adapters against the
same immutable snapshot, disabled startup, re-enable and concurrent readers. Keep the old
call path until the phase is verified. Rollback is flag-off or revert of the extraction
commit; no state deletion, hash regeneration or migration downgrade. Verify that saved jobs,
conversation context, package references and held operations still resolve after rollback.

Primary risks are identity collapse, conflated eligibility/readiness, freshness cache drift,
changed ordering/tie breaks, auth leakage and accidentally charging read-only work. Treat
any such mismatch as a failed acceptance case, not an expected cleanup. Keep all live
execution parked and no remote provider calls during implementation.
