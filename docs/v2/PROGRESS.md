# CareerPilot V2 progress

## Local integration status

Local source checkpoints cover Phases 4 through 14. See the verification matrix for partial capabilities and remaining work. Phase 14 integration evidence and unverified items are tracked in [the verification record](LOCAL_VERIFICATION.md). Use the [disposable guide](LOCAL_WORKBENCH.md). No live activation is authorized. The sections below retain the earlier checkpoint history.

## Original selection and checkpoint

- **Phase 1 complete locally on 2026-12-18.**
- Working checkout `D:\CareerPilot-V2`, existing branch `careerpilot-v2`.
- Starting verified Phase 0 checkpoint: `1efa4fddb33960dfa46eadc1eedf26e8113da389`.
- Historical application baseline: `d1ea084b6347c0fa12b77b518a29bb863c726258`.
- Phase 0 completed 2026-12-17: 1,733/1,733 passed in 549.39 seconds. Its regression,
  performance and original Phase 1 plan remain unchanged. Original raw evidence is retained
  under ignored `private/phase1/phase0-evidence`.

## Implemented scope

Shared `app.opportunities` owns additive provider/legacy identity, projection, evidence,
typed queries, filters, stable ranking, freshness, saved-state interpretation and bounded
catalogue reads. `repositories.planning` retains the identical model, defaults and lock.
Imports of dashboard product fell from 17 to 2; all 14 non-dashboard callers are removed.
Legacy wrappers preserve keys, hashes, API envelopes, conversation context, both tracks,
typed-chat consent, shared contact windows and weekday/all-days policy paths.

Existing browser views use one additive authenticated read adapter. No UI redesign,
mandatory dependency, schema migration, new runtime flag or execution authority was added.
The browser synchronizes alerts before reading its initial snapshot; later stale reads can
refresh that complete snapshot once. Mutation guards and uncertain-action holds remain.

## Verification and remaining risks

- First full suite: **1,824 passed**, 0 failures/errors/skips/deselections, 560.01 seconds.
  XML identity comparison proves all 1,733 original cases plus 91 new cases ran.
- Final new-case review: **91 passed in 9.88 seconds**. The subsequent startup-order fix
  passed **6 API/browser cases in 8.61 seconds**. The second full run passed **1,824/1,824**
  in 630.69 seconds with zero failures, errors, skips or deselections.
- After that run, moved the default Chat selection before loading to preserve early Discover
  clicks. Strengthened the new browser regression and benchmark readiness checks. **91/91**
  focused cases passed in 36.42 seconds on fresh Windows PostgreSQL 17.12. The two full
  runs used disposable Docker PostgreSQL 17.12. Targeted counts overlap the full runs.
- Ruff, 300 Python syntax checks, 11 JS/CJS syntax checks, both Node checks and AST
  preservation/dependency review passed. Existing tests/assertions remain unchanged.
- The first benchmark exposed an avoidable startup reload (35 browser SQL statements).
  Reordering alert synchronization reduced it to 23 vs 21 in Phase 0. The comparable
  benchmark preceded the final navigation fix. Desktop/mobile load and search remained
  69.4%/110.0% slower, concurrent read batches 34.9% slower. Product reads used 11 SQL
  statements and repeat discovery used 1,502. See the performance report for all p95s.
- The publication audit found no credential patterns or missing public documents across
  415 files and 684 Git objects. The release manifest was regenerated from reviewed files.
- Local screenshots are synthetic and ignored. Live providers, deployed images, exhaustive
  accessibility and production capacity are not verified. No real external action occurred.

Remaining debt: broad planning JSON/version lock, full-catalogue/route-file work, row-wise
upserts, hard-coded tracks and legacy malformed-null timestamp/provenance behavior.
See [implementation report](PHASE_1_REPORT.md), [performance](PHASE_1_PERFORMANCE.md),
[compatibility](COMPATIBILITY.md) and [technical debt](TECHNICAL_DEBT.md).

Rollback is a complete revert of the Phase 1 commit, with paired UI assets and publication
metadata. No database downgrade, data deletion or hash regeneration is needed. Do not reset
user work or restart deployed services. Original operator working files remain untouched.

The temporary native cluster and runtime were removed. Docker was offline on resumption.
Removal of the earlier stopped Docker test container remains unconfirmed. See the report
for its exact identity. Do not start deployed services for cleanup.

The local checkpoint is the commit containing this entry on `careerpilot-v2` with subject
`phase 1: extract shared opportunity services and preserve legacy application contracts`.
Resolve it with `git log -1 --format=%H --grep="^phase 1: extract shared opportunity services"`.
No push or merge. **Stop after Phase 1.** The [Phase 2 plan](PHASE_2_PLAN.md) requires
separate selection. No Phase 2 implementation has begun.

## Phase 2A selected locally on 2026-12-18

Starting point 29d910745dc773e3bd3d09539f7285d329c6e089. One portal evidence snapshot
per projection, shorter read transactions and no second deep copy of returned page rows.
See [four benchmark runs and limits](PHASE_2_PERFORMANCE.md). No schema or execution
change in this checkpoint. Phase 2B follows a successful complete regression check.

## Phase 2B local checkpoint

Phase 2A commit 6cd00eacc8538fb51569c9206cfd8deab8207a49 passed 117 targeted
cases and then 1,826 in a complete fresh run. The first full attempt had one Chromium
startup failure. The unchanged rerun preserved every Phase 1 case by XML identity.

Default-off authenticated candidate storage, version comparison and restore, personal
search, configurable windows and the resumable legacy importer are covered by 101
targeted passes including 22 profile cases. The test count overlaps previous runs.
See [profile lifecycle](PROFILE_ARCHITECTURE.md) and [migration guide](MIGRATION_GUIDE.md).
The first new database tests detected a timezone-dependent digest. Canonical UTC
instants fixed the mismatch. No legacy writer, live authority or production migration
was switched. Guided onboarding is the next local checkpoint.

## Phase 2C local checkpoint and stop

Phase 2B is 29853365c15076b5aa6b3f7bbca2b0ed56bf3740. The commit containing this entry
completes local Phase 2 with guided onboarding, bounded resume proposals, personal
search and read-only preparation review. The feature remains disabled by default.
The final complete suite passed 1,859 cases with zero failures, errors, skips or
deselections. All 1,824 old case identities were retained. No external readiness
claim or production rollout follows. See the [report](PHASE_2_REPORT.md),
[local guide](ONBOARDING.md) and [Phase 3 plan](PHASE_3_PLAN.md).
This was the final Phase 2 checkpoint.

## Phase 3A local checkpoint and stop

Phase 2 ended at 4f5bb3f8048ddfef6759db74e567f1220b068465. Phase 3A adds
the approved [Vue frontend](FRONTEND_ARCHITECTURE.md), [Aurora design](DESIGN_SYSTEM.md)
and default-off authenticated simulation mount. All 1,859 existing cases
were retained. The full suite passed 1,861 tests. Nine Vitest cases and
eight Playwright cases passed, including automated accessibility checks.
See the [report](PHASE_3A_REPORT.md) and [client baseline](FRONTEND_PERFORMANCE.md).
This is a synthetic prototype with no live authority. [Phase 3B](PHASE_3B_PLAN.md)
is planning only and has not started.

## Phase 3B local checkpoint

After explicit selection, Phase 3B added opt-in local reads and versioned
bookmarks to the approved Aurora frontend. It retains the standalone demo,
legacy workspace and all existing execution gates. All 1,861 previous
Python tests were retained. The full suite passed 1,866 tests, plus 11
Vitest and 12 Playwright cases in their respective suites. See the
[checkpoint report](PHASE_3B_REPORT.md), [performance](FRONTEND_PERFORMANCE.md)
and [future assistant requirements](FRONTEND_ARCHITECTURE.md).
No deployment, provider activation or subsequent phase follows from this work.

## Phase 3C · Personalized home

[Local checkpoint](PHASE_3C_REPORT.md) from 073330f631c12bab90c27ddddc1417cc0559ae87. Six focused PostgreSQL cases passed, plus Ruff, Vue build and lint. Actual Chromium renders verified empty and populated states, refresh, 1440 and 390 widths.
See [tracker](PHASE_3_EXECUTION_TRACKER.md) for limits, rollback and next steps.

## Phase 3D · Connected discovery and comparison

[Local checkpoint](PHASE_3D_REPORT.md) from 583ee591158a1842dd7d1240deb8568a9a923ead. Eight focused integration checks passed covering filters, expiry, duplicate ordering, saved searches, bookmark conflicts and profile boundaries. Production build, lint and a live loopback Chromium journey passed including 390px filters, comparison, details, saving a search and a company lookup.
See [tracker](PHASE_3_EXECUTION_TRACKER.md) for limits, rollback and next steps.

## Phase 3E · Assisted application tracking and calendar

[Local checkpoint](PHASE_3E_REPORT.md) from be41328e3fcf48cc4e163c19b0d046c1da429c9b. Ten focused tests passed, including transition, stale version, evidence, invalid target and duplicate calendar checks. Production build, lint and loopback Chromium verified drag cancellation, keyboard confirmation, list and month views.
See [tracker](PHASE_3_EXECUTION_TRACKER.md) for limits, rollback and next steps.

## Phase 3F · Profile, onboarding and settings

[Local checkpoint](PHASE_3F_REPORT.md) from 68b76578b4a47c015bb5b3c9c025559406eba7ed. 39 targeted profile and Aurora cases passed. 11 Vitest tests, lint and production build passed. Chromium covered phone onboarding, DOCX proposals, confirmation, rejection, local base selection, persisted bookmarks, editing, restore, two windows, preferences, settings and previews.
See [tracker](PHASE_3_EXECUTION_TRACKER.md) for limits, rollback and next steps.

## Phase 3G · Unified contextual assistant

[Local checkpoint](PHASE_3G_REPORT.md) from c6b3769a037c41b1826aafc7495148ecf68e072a. 71 targeted cases passed including controlled model consent, recovery, legacy retention, blocked requests, STOP and version checks. Ruff, typechecked production build, lint and a disposable Chromium workflow passed. Tested switching modes, history restoration, replacement of opportunity context, mobile Enter, escaped text, rename, deletion, provider unavailability and unsent previews. Session expiry across screens is included in 3H.
See [tracker](PHASE_3_EXECUTION_TRACKER.md) for limits, rollback and next steps.

## Phase 3H · Frontend integration and verification

[Local checkpoint](PHASE_3H_REPORT.md) from 7b4ac431f15b337154b28f860e2fe3939b18db9b. 1,874 Python cases passed with 0 failures, errors or skips. The 1,866 baseline identities and all eight new tests were present. 11 Vitest cases passed. The same 15 Playwright tests passed in Chromium, Firefox and WebKit. Real connected journeys used Chromium. The final connected layout matrix passed 198 checks, 36 axe scans and 48 native zoom checks.
See [tracker](PHASE_3_EXECUTION_TRACKER.md) for limits, rollback and next steps.

## Local V2 phase 4 / reviewed discovery and watchlists

Parent f2c968bc7bf883962906f09a4e3a021b6a6bf4fd on careerpilot-v2. Reviewed capture and watchlist on Companies. Preserves distinct source aliases and marks partial failures stale. Imports use pasted content and public HTTPS references without fetching. Live adapters stay unchanged. No new source permission. Next phase 5.

Checks 15 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 5 / personalised search

Parent 9c8fca8770be7f92c1486447743916ff0fefb3a6 on careerpilot-v2. Shared deterministic filters, explainable priorities, recent and named searches and feedback. Unavailable contact history is held. No model downloads or default scoring changes. Next is assistant context.

Checks 3 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 6 / scoped assistant tools

Parent 2d5dc7cdeff687e4a5856e5ef976e194019b264d on careerpilot-v2. Aurora reads the last scoped result snapshot with changed-evidence holds. One optional local LangGraph node, never a model executor. Only recognised filters are interpreted. Legacy chat routes and consent remain intact.

Checks 17 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 7 / outreach review and inbox holds

Parent b51e2a13bb3891f412d842228cfa6a078af6f7c3 on careerpilot-v2. Local draft queue with evidence and attachment bindings. Edited previews expire. Synthetic inbox reconciliation only. Reading, verification, and dispatch remain outside this desk.

Checks 55 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 8 / evidence studio and private exports

Parent 51890865dbd5c04c6d31a3501a535534a661b0bc on careerpilot-v2. Confirmed profile facts with reversible selections and separate PDF, DOCX and TeX drafts. Unsupported PDF characters are held. Selected repository and scoped object storage interfaces tested with fakes only.

Checks 8 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 9 / bounded inventory workers

Parent 77048ae03be18c1f1cd7da1ff68d1a2870e17f77 on careerpilot-v2. Locked inventory processing with durable identities and bounded retry state. Celery exercised eagerly in memory. Redis client configured offline. Docker profile requires a separately provisioned marked test database on the isolated network. No active consumer of campaign requests.

Checks 10 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 10 / inactive automation builder

Parent a418476c5b941a7a6c6481c4966544592da6c473 on careerpilot-v2. Typed workflow templates, explicit filters, previews, revisions and duplicate-safe simulated occurrences. No external trigger or active rule. Unknown contact history holds drafts.

Checks 12 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 11 / calendar practice and activity digest

Parent 9704f702d616ad06af9fe2061a701ed8684716cc on careerpilot-v2. Private action inbox with explicit offsets, calendar export, rolling skill sample and practice prompts. Unconnected mail analytics remain unavailable in the UI. Tested event counts on a separate synthetic sample.

Checks 14 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 12 / offline benchmark and readiness

Parent 5be6d220274cf07f45888ba77bb673ef1063e936 on careerpilot-v2. Versioned local benchmark uses retained labels. No MiniLM assets or cross encoder. Manual CI definition only. Readiness contains aggregates. No remote telemetry.

Checks 15 focused pytest passes. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 13A / isolated account adapter

Parent 80f816cdf26c97bacb7c937c6e13ed345a0fa7d3 on careerpilot-v2. Opt-in memory adapter with host-supplied sessions. Revocable memberships and account-private records, events, downloads and job resolution. Operator access requires a separate exact operator mapping. No hosted account mode.

One focused pytest check passed. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 13B / opt-in listing capture

Parent 3c5a4e9f8b6d75062eb4b77fccdeb4e2745a66e7 on careerpilot-v2. Uninstalled source package. Explicit selection preview and manual handoff into Companies. Local mock field only. No launcher secrets or submission.

One focused pytest check passed. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 13C / consent-based referral drafts

Parent 68c0f0793bea189c2db43c98c6afd5c78a375827 on careerpilot-v2. Optional private referrals and editable reminders with withdrawal holds. Disabled by default. No inferred contacts or messages.

One focused pytest check passed. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## Local V2 phase 14 / integration evidence and disposable demo

Parent 9193f37dcdaa52c495caf711c3d161ab917fe96c on careerpilot-v2. Local integration, account row isolation, repeatable browser smoke, dormant optional adapters and setup guide. See docs/v2/LOCAL_VERIFICATION.md for the exact regression matrix and partial scopes. No application authority changes. Next steps require integration work or separate external approval.

Checks are detailed in the verification matrix. Rollback and limits are in the local handoff. No live activation. Checkpoint subject matches this section.

## R1 / local correctness

Parent e41079c6d2ff59c9c3bb875d450c50fdf44d938e on careerpilot-v2. Corrected work authorization, unpaid filtering, explicit skill search, selected-role CV previews and pending draft totals. The desk adds `activeReviews`. No new flag, schema or execution authority.

Verified locally with 1,924 Python tests including 27 R1 cases, 11 Vitest tests, 15 Playwright scenarios and two connected smoke runs. See the [R1 correctness report](R1_CORRECTNESS_REPORT.md) for evidence, limitations and rollback to the parent. Stop at R1. Workspace ownership and competing-trigger recovery remain separate P0 work.

Local checkpoint subject `fix: enforce eligibility and search rules, resolve CV context and reconcile draft reviews`.

## R2A / local ownership

Parent 77190622952606eaaf1766f9741c4c461705ca6b on careerpilot-v2. Optional verified host with separate disposable databases and document roots. No persistent migration or additional execution authority. The affected 192 Python cases, 11 Vitest, 15 Playwright, two operator journeys and the multi-session smoke passed. See [ownership report](R2A_WORKSPACE_OWNERSHIP.md) for the isolation model, remaining host requirements and rollback. Next authorized step is local execution recovery.

Checkpoint subject `fix: enforce workspace ownership across local product sessions, files and tasks`.

## R2B / local execution and recovery

Parent 9c1471686131d7ff30a6d2dc1006cd22ba5b7e93 on careerpilot-v2. Reused the existing outreach operation, application attempt, budget and outbox. Duplicate triggers share a decision. Recovery fences previous workers and holds possible effects for reconciliation. No new external execution authority or persistent migration.

The final local run passed 1,963 Python tests including 27 R1, 10 R2A and 29 R2B, 11 Vitest, 15 Playwright, two connected operator journeys and the multi-session workspace smoke. The [execution report](R2B_EXECUTION_RECOVERY.md) records attempt counts, synthetic boundaries, interrupted checks and rollback. Stop after R2. R3 requires separate authorization.

Checkpoint subject `fix: fence duplicate dispatch and preserve uncertain outcomes across worker recovery`.

## R3 / local discovery ingestion

Parent d5dddc5cf1cfa8c16b7756674d440ca3a63b586f on careerpilot-v2. Bounded PostgreSQL inserts, conflict updates and per-company duplicate review retain the existing service transaction, lock, ownership and run evidence. No migration or external activation. At 10,000 unchanged rows, the local three-trial median fell from 84.286 s to 2.146 s. SQL calls fell from 30,002 to 122. See [R3 measurements](R3_INGESTION_REPORT.md) for memory, timing variance, reader controls and rollback.

The full suite passed all 1,981 cases including the original 1,963 identities and 18 R3 cases. Also verified 11 frontend unit tests, 15 browser scenarios, two connected operator journeys, the workspace smoke and five R1 probes. Stop at R3.

Checkpoint subject `perf: batch discovery writes and per-company duplicate review without changing results`.

## R4A · Local manual board discovery

Parent `533a7663e1d59c5366fa0d97af70f45ff28ab65f`. Discover now offers scoped manual refresh and recorded source status through the shared R3 ingestion and Aurora reader. Normal launch remains off. See [source setup](LOCAL_WORKBENCH.md), [contracts](API_CONTRACTS.md) and [evidence and limitations](R4A_DISCOVERY_REPORT.md).

Full Python verification retained 1,981 R3 identities and added 21, all passing. Frontend verification covered 11 unit cases, 15 existing browser scenarios and four additional recorded journeys. The 10,000-record core repeat took 2.062 seconds median and 122 SQL calls. The separate one-board connected repeat took 3.527 seconds. No live provider or recurring operation. Stop at R4A.

Checkpoint subject `feat: connect manual employer board discovery to Aurora with workspace-bound refreshes`.

## R4B preparation · 22 December 2026

[FreeHire India readiness and offline evidence](R4B_PILOT_READINESS.md) records the coverage and Windows journal fixes and the dedicated single-use launcher. No personal read has been approved or attempted. Standing configuration is unchanged. Enterpret remains pending. R5 has not started.

Checkpoint subject `feat: prepare a single-use personal FreeHire India search and harden discovery evidence`.

## R5 · Personalized matching and recommendation quality

R5A is checkpoint `c4650e44e01ef97f32ca9ba81227a2a9a8bb4420`. [The contract](R5A_MATCHING_CONTRACT.md) covers personal eligibility across Discover, assistant, saved searches and inactive preview. Explanations, comparison, profile preferences, history and reversible feedback were exercised on local fixtures.

R5B adds scoped local retrieval, bounded fusion and optional reranking interfaces. The [evaluation report](R5B_RANKING_EVALUATION.md) covers the fixed historical comparison, service-level conflict checks, synthetic judged rankings, performance regression and verification. The default stays keyword. BM25 improved average NDCG@3 on six held-out queries without improving precision at two. No live or model-backed claim follows. Pinned MiniLM files are missing and there is no approved cross-encoder. A separate decision is needed before external acquisition.

The local R4B FreeHire pilot is spent. R5 neither consumed nor removed its receipt. Permanent live access remains disabled and Enterpret stays pending. No R6 work, operational migrations, external actions or scheduling.

Checkpoint subject `feat: evaluate local ranking and gate optional retrieval pending model verification`.

## R6A · Aurora conversation

The [assistant contract](R6A_CONVERSATIONAL_ASSISTANT.md) records the original flow and measured overhead. Named threads now preserve typed R5 filters, page-scoped references and preview evidence. Authenticated desktop and mobile checks cover the permitted enquiry, missing evidence, reorder and process restart. No provider or consequential command was activated. R6A remains an advisory local interface.

Checkpoint subject `feat: preserve Aurora conversation references and ground local previews`.

## R6B · Local planning and evaluation

R6A is `a851e67ad4fa6dd02b0b454c6b9da9e5fe80d032`. [R6B](R6B_ASSISTANT_EVALUATION.md) verifies typed local planning, source-bound previews, authority checks, cancellation, proposal-only handoffs and a real LangGraph traversal with simulated proposals. All 50 synthetic evaluation cases passed. No external action, authorized-command replay, provider inference or live activation was performed by this planner.

The full Python run passed 2,145 tests with all 2,120 previous identities retained. The frontend suites retained 11 unit and 15 browser scenarios. Separate connected checks cover isolation, R1, the four recorded board journeys, R5 matching and R6 desktop and mobile interaction. The linked evaluation includes timings, limitations and rollback instructions. The R4B grant remains spent. R7 is outside this checkpoint.

Checkpoint subject `feat: bound Aurora tool plans and verify grounded local answers`.

## R7A · [Local checkpoint](R7A_OUTREACH_REVIEW.md)

R6B is `f3ce4da79afe49c7a27832fb6bb71ae4c1bbff2b`. Connected saved reviews preserve the R6 source, exact PDF and grounded evidence. Ordinary use is draft only.

## R7B · [Local checkpoint](R7B_CONTROLLED_HANDOFF.md)

R7A is `86dc57a74af208a3626ae2c776a7f8eb20c3b29d`. Exact approval and explicit recording-only dispatch share existing campaign and outreach decisions. The API refuses ordinary sessions.

## R7C · [Local checkpoint](R7C_REPLY_MONITORING.md)

R7B is `4ac9d7e76537fc11cb4d9e2a6f20e827b2ad0fae`. The private timeline, bounded history replay and follow-up controls passed in local simulation. 2,193 Python, 13 frontend and 15 Playwright tests passed. Live providers and schedules remain disabled. Stop before R8.

## R8A · [Local checkpoint](R8A_EVIDENCE_LIBRARY.md)

Staged private PDF/DOCX review, structured contributions and immutable profile revisions. R7C baseline preserved. Synthetic inputs only.

## R8B · [Local checkpoint](R8B_TAILORING.md)

Versioned local tailoring from stable R6 targets or private pasted descriptions. The manual Studio remains available.

## R8C · [Local checkpoint](R8C_EXPORTS_AND_HANDOFF.md)

R8C adds a private export manifest, content-checked downloads and exact application and enquiry references. The final local run passed 2,212 Python tests including all R7C identities, 14 frontend tests and 15 Playwright scenarios. Desktop and phone verified 16/16 file downloads. The original CV v2 and package remained unchanged. Explicit replacement on the separate draft cleared approval. Direct PDF and compiled XeLaTeX pages were inspected. Word layout remains unverified. See the linked report for synthetic timing ranges, limitations, demo and rollback. No live activation.

## R9 · [Local workers and recovery](R9_WORKERS_AND_RECOVERY.md)

Parent c6c70ec81603d98e31e390d504b5df60f7c00349 on careerpilot-v2. Connected jobs stage reviewed imports, Studio exports and private digests. R7 recording requests are explicit and cannot be retried by the worker. New /jobs routes use the existing workspace guards and private PostgreSQL planning schema. No persistent migration or provider activation.

2,230 Python tests, 15 Vitest cases, all 15 Playwright scenarios, both connected job journeys, original workspace smoke in both modes, recording-only recovery, eager Celery and the offline publication audit passed. The live broker profile remains unverified and off. For rollback omit --jobs and disable CAREERPILOT_LOCAL_JOBS. Existing history and holds survive. No R10 work started.

Checkpoint subject `feat: add fenced local workspace jobs and recover safe work without replaying dispatch`.

## R10A · [Local checkpoint](R10A_AUTOMATION_BUILDER.md)

Introduced opt-in chat and editor proposals, scoped previews and immutable inactive rules. R5 shared fixture verified at 4/7/8. Legacy simulations retained.

## R10B · [Local checkpoint](R10B_TRIGGER_AND_RECOVERY.md)

Added authenticated synthetic occurrence admission, durable local work, cutover and bounded retention. No scheduler or credentials in the workflow export.

## R10C · [Local checkpoint](R10C_AUTOMATION_JOURNEY.md)

Connected the disposable HTTP trigger to the R9 worker, R5 selection, separate R7 reviews and R8 CV drafts. Recovered five unique items after interrupting at two. Rehearsals use stored data. Keep workers and automations disabled outside disposable tests.

## R11A · [Local checkpoint](R11A_CALENDAR_AND_ACTIONS.md)

Added opt-in local rounds, dated and unresolved actions, scoped calendar export and recording-only adapter. No schedule, invitation or live account.

## R11B · [Local checkpoint](R11B_INTERVIEW_PREPARATION.md)

Added role and round preparation, historical CV selection, checklist practice, task revisions and a skill-demand view. R10 rehearsal uses reviewed evidence only.

## R11C · [Local checkpoint](R11C_ANALYTICS_AND_DIGESTS.md)

Added opt-in outcome reporting to Overview, Calendar, assistant and in-app reviews. Verified the January result of 2 / 5 (40%), the 12-hour median and the 99-hour follow-up control. All 2,291 Python tests passed. A separate R9 mobile expiry timeout passed unchanged in isolation. Independent worker authority and live integrations remain open. R11 ends here.

## R12A · [Local checkpoint](R12A_IDENTITY_AND_WORKSPACES.md)

Added an isolated sign-in issuer, rotating local sessions, database membership checks, role restrictions and resumable disposable setup. Verified two independent users and a third shared member. Legacy operator launchers stay separate.

## R12B · [Local checkpoint](R12B_WORKER_AUTHORIZATION.md)

Standalone disposable consumers recovered five reviews without reranking and stopped at two on removal. Local worker, retention and affected regression checks passed. Real infrastructure remains off.

## R12C · [Local checkpoint](R12C_EVALUATION_AND_CI.md)

Quick and full offline checks passed. All 2,291 baseline identities and markers retained. Results include 2,302 Python, 15 frontend, 15 Playwright and 50 assistant cases. A staging guard caught a relocated R6 output. The original evaluator is byte-identical and its 50 cases passed again.

## R12D · [Local checkpoint](R12D_RELEASE_READINESS.md)

The local release candidate includes a two-user student walkthrough, isolated table and document restore and a standalone rehearsal command. See the local decision and prerequisites in this checkpoint. Private pilot, distributed infrastructure, live providers and public access remain blocked.

## Completion run · [Local checks and limitations](COMPLETION_STATUS.md)

- A1 at 2b550d3 exercised one review, pause, cancellation and reconciliation. Next came assistant accounting.
- A2 at 753ebe6 bounded output and fixed fractional charges. Next came ownership recovery.
- A3 and A4 at 7928b94 verified upgrades, open views and historical Studio exports. The subsequent original-command replay and Word checks are recorded in the linked log.
- B1 starts with one shared source of company history and route decisions. All external services remain off.

## Windows daily use and local evidence

A private local workspace now opens from a Windows shortcut and keeps its database, documents and exports across sessions. The initial backup passed a separate restore. Follow [the daily guide](PERSONAL_WORKSPACE.md). The [current verification record](LOCAL_ACCEPTANCE.md) covers the scoped recovery, ranking, toolbar, paging, stream and desktop changes. The register records 137 offline verifications and 45 other statuses. No live action or schedule is enabled.

## Local model and integration checks

Revision `6c37804` verified CP066 with the pinned CPU model and CP108 with an offline Studio preview and a separately authorized two-read public GitHub check. The [integration report](LOCAL_INTEGRATIONS.md) records per-method results, the Google permission fix, independent Celery delivery and remaining gates. The register now lists 139 offline verifications and 43 other statuses. No recurring job, external provider grant or public deployment was activated.
