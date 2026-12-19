# Phase 3 local execution tracker

Branch careerpilot-v2. Parent 073330f631c12bab90c27ddddc1417cc0559ae87.
The user authorized 3C through 3H in order with a checkpoint after each.
All work uses the local simulation flag, one authenticated workspace and disposable tests.
No Phase 4 implementation. The reports below supply the detailed coverage matrix.

| Requirement | Existing implementation | Missing functionality and planned change | Acceptance | Status | Limits |
| --- | --- | --- | --- | --- | --- |
| 3C.1–4 Home | Timezone, agenda, recommendations, actions | Add priority ordering, freshness, activity and manual refresh | New, incomplete and returning profiles, day boundaries, holds, mobile and counts | Verified locally | No live feeds |
| 3D.1–6 Discover | Versioned search and bookmarks | Add filters, views, details, comparison, companies and saved searches | 500+ listings, conflicts, restore and keyboard | Verified locally | No crawling |
| 3E.1–4 Tracking | Read-only assisted records and agenda | Audit transitions, implement board, evidence, manual changes and monthly calendar | Conflict, rollback, holds, dates and keyboard | Verified locally | No submission |
| 3F.1–6 Candidate | Profile API and original editor | Add onboarding, facts, history, preferences, documents and settings | Upload, reject, restore and stale edits | Verified locally | Local documents only |
| 3G.1–5 Assistant | Stored conversations and separate demo | Share a thread across quick, docked and full modes | Restore, context, drafts, unavailable provider, unsafe content | Verified locally | No activation |
| 3H.1–9 Verification | 3B regression baseline | Exercise workflows, accessibility, performance and release checks | Full identity comparison and local audit | Verified locally | Browser support measured locally |

Each entry records its starting commit. Exact changed files are available from
`git diff --name-only START END` with the next entry's start as END or HEAD for the last entry.
Disable with the original launcher without --aurora-connected. This preserves all records.

## 3C · Personalized home

Local checkpoint starting at 073330f631c12bab90c27ddddc1417cc0559ae87. [Report](PHASE_3C_REPORT.md).

- Reused the 3B snapshot and existing preference and ranking logic. Added manual refresh, completion and source freshness, daily priorities and filterable activity.
- Changed files include `backend/app/dashboard/aurora_data.py`, `backend/app/dashboard/aurora_home.py`, `backend/tests/test_aurora_phase3.py`, `frontend/src/features/opportunities/OpportunityCard.vue`, `frontend/src/features/overview/OverviewPage.vue`, `frontend/src/features/overview/DailyBrief.vue`, `frontend/src/layouts/Panels.vue`, `frontend/src/styles/workspace.css`, `frontend/src/types/demo.ts`, `frontend/src/types/local.ts`, the report, tracker, progress log, publication allowlist and manifest.
- Six focused PostgreSQL cases passed, plus Ruff, Vue build and lint. Actual Chromium renders verified empty and populated states, refresh, 1440 and 390 widths.
- With 500 synthetic listings, five warm browser reads measured 75.8 ms median for Overview (10 SQL statements) and 67.5 ms for search (8).
- The profile host exposes no live replies, verification expiry or campaign execution feed. Those sources are absent. With profiles disabled the connected mount remains unavailable by design.
- Next step · 3D.

## 3D · Connected discovery and comparison

Local checkpoint starting at 583ee591158a1842dd7d1240deb8568a9a923ead. [Report](PHASE_3D_REPORT.md).

- Added server filters, stable sorting, card and list views, comparison, company search and versioned saved searches.
- Changed files include `backend/app/dashboard/aurora_data.py`, `backend/app/dashboard/aurora_discovery.py`, `backend/app/opportunities/search.py`, `backend/tests/test_aurora_phase3.py`, `frontend/src/api/local.ts`, `frontend/src/features/opportunities/LocalSearch.vue`, `frontend/src/features/opportunities/OpportunityCard.vue`, `frontend/src/features/opportunities/SearchPage.vue`, `frontend/src/features/opportunities/CompaniesPage.vue`, `frontend/src/features/opportunities/CompareRoles.vue`, `frontend/src/features/opportunities/DiscoveryFilters.vue`, `frontend/src/layouts/Panels.vue`, `frontend/src/layouts/Sidebar.vue`, `frontend/src/router.ts`, `frontend/src/styles/workspace.css`, `frontend/src/types/local.ts`, the report, tracker, progress log, publication allowlist and manifest.
- Eight focused integration checks passed covering filters, expiry, duplicate ordering, saved searches, bookmark conflicts and profile boundaries. Production build, lint and a live loopback Chromium journey passed including 390px filters, comparison, details, saving a search and a company lookup.
- 500 synthetic listings rendered eight items on page one. A warm search took a median 55.6 ms across five requests with eight SQL statements in the first browser run. Initial company inspection used approximately 19.55 MiB JS heap. A separate 2,500-row projection returned eight items on page 312 of 313 in 94 and 93 ms.
- Catalogue projection is still linear. Contact flags are historical only. No contact discovery, provider use, imported fictional data or automatic submissions. Full browser regression is scheduled for 3H.
- Next step · 3E.

## 3E · Assisted application tracking and calendar

Local checkpoint starting at be41328e3fcf48cc4e163c19b0d046c1da429c9b. [Report](PHASE_3E_REPORT.md).

- Added a stage board, list, filters, keyboard and drag confirmation, evidence timeline, month view and manual event form.
- Changed files include `backend/app/dashboard/aurora_data.py`, `backend/app/dashboard/aurora_tracking.py`, `backend/tests/test_aurora_phase3.py`, `frontend/src/features/planner/PlannerPage.vue`, `frontend/src/types/local.ts`, `frontend/src/features/planner/ApplicationsBoard.vue`, `frontend/src/features/planner/WorkspaceCalendar.vue`, the report, tracker, progress log, publication allowlist and manifest.
- Ten focused tests passed, including transition, stale version, evidence, invalid target and duplicate calendar checks. Production build, lint and loopback Chromium verified drag cancellation, keyboard confirmation, list and month views.
- At 500 test roles, Overview median was 60.4 ms with 10 SQL statements before adding a case. Assisted history adds one batched query when cases exist.
- Only existing event types are offered. The ledger has no reliable link between free-form calendar entries or correspondence and individual assisted cases. No follow-up schedule, new employment evidence or enquiry-to-application conversion was introduced.
- Next step · 3F.

## 3F · Profile, onboarding and settings

Local checkpoint starting at 68b76578b4a47c015bb5b3c9c025559406eba7ed. [Report](PHASE_3F_REPORT.md).

- Exposed the existing profile lifecycle through lazy local Profile and Settings routes. Blank and résumé starts use the server onboarding step. The explicit example is read-only and creates no profile.
- Changed files include `backend/app/dashboard/aurora_data.py`, `backend/tests/test_aurora_phase3.py`, `frontend/eslint.config.js`, `frontend/src/api/local.ts`, `frontend/src/features/overview/OverviewPage.vue`, `frontend/src/layouts/Sidebar.vue`, `frontend/src/router.ts`, `frontend/src/types/local.ts`, `frontend/src/features/profile/FactEditor.vue`, `frontend/src/features/profile/ProfileHistory.vue`, `frontend/src/features/profile/ProfilePage.vue`, `frontend/src/features/profile/ProfilePreferences.vue`, `frontend/src/features/profile/ResumeReview.vue`, `frontend/src/features/profile/SettingsPage.vue`, `frontend/src/features/profile/types.ts`, the report, tracker, progress log, publication allowlist and manifest.
- 39 targeted profile and Aurora cases passed. 11 Vitest tests, lint and production build passed. Chromium covered phone onboarding, DOCX proposals, confirmation, rejection, local base selection, persisted bookmarks, editing, restore, two windows, preferences, settings and previews.
- With 500 test listings the overview median was 53.5 ms across five warm requests and 10 SQL statements. Profile editing loads on demand.
- Portfolio URLs carry supported professional links. There is no separate social-network schema. Existing preference fields outside these editors are preserved. Uploads require readable text. No OCR, new generation or external integration activation.
- Next step · 3G.

## 3G · Unified contextual assistant

Local checkpoint starting at c6b3769a037c41b1826aafc7495148ecf68e072a. [Report](PHASE_3G_REPORT.md).

- One authenticated conversation log backs quick questions, the adjustable desktop dock and the full dialog. Alt+J opens the assistant. A dashboard question starts without an implicit reference. Explicit opportunity, application and profile references can be inspected, removed or replaced. Saved thread selection restores the last recorded reference. The server rechecks record identity and profile revision. Search, rename and deletion with confirmation operate on the existing bounded history. Legacy turns are protected against deletion.
- Changed files include `backend/app/dashboard/aurora_assistant.py`, `backend/app/dashboard/aurora_data.py`, `backend/tests/test_aurora_phase3.py`, `frontend/src/stores/conversation.ts`, `frontend/src/features/overview/LocalCommand.vue`, `frontend/src/features/overview/OverviewPage.vue`, `frontend/src/features/profile/ProfilePage.vue`, `frontend/src/features/planner/ApplicationsBoard.vue`, `frontend/src/features/assistant/ConversationPanel.vue`, `frontend/src/features/assistant/conversation.css`, `frontend/src/features/assistant/LocalMessage.vue`, `frontend/src/layouts/AppShell.vue`, `frontend/src/types/local.ts`, `frontend/src/features/profile/FactEditor.vue` (formatter only), the report, tracker, progress log, publication allowlist and manifest.
- 71 targeted cases passed including controlled model consent, recovery, legacy retention, blocked requests, STOP and version checks. Ruff, typechecked production build, lint and a disposable Chromium workflow passed. Tested switching modes, history restoration, replacement of opportunity context, mobile Enter, escaped text, rename, deletion, provider unavailability and unsent previews. Session expiry across screens is included in 3H.
- The connected conversation chunk adds 4.37 kB gzip JS and 1.33 kB gzip CSS on demand. Five warm 500-listing reads measured 22.3 ms median for overview and 19.9 ms for search.
- Local tools only. No streaming contract, generated content provider, authorization or execution controls in this view. History is bounded to the existing last 60 turns across conversations. Draft approval, contact selection and reconciliation remain in existing workflows. Physical mobile keyboard and screen reader checks remain manual.
- Next step · 3H.

## 3H · Frontend integration and verification

Local checkpoint starting at 7b4ac431f15b337154b28f860e2fe3939b18db9b. [Report](PHASE_3H_REPORT.md).

- Hardened the session boundary, fixed stale search invalidation during assistant writes, adjusted keyboard and confirmation controls and verified the complete local interface. The release keeps the original local host opt-in and uses the existing session and authorization boundaries.
- Changed files include `frontend/eslint.config.js`, `frontend/playwright.config.ts`, `frontend/src/api/local.ts`, `frontend/src/features/assistant/ConversationPanel.vue`, `frontend/src/features/assistant/conversation.css`, `frontend/src/features/profile/ProfilePage.vue`, `frontend/src/layouts/AppShell.vue`, `frontend/src/layouts/Sidebar.vue`, `frontend/src/main.ts`, `frontend/src/stores/workspace.ts`, `frontend/src/styles/workspace.css`, `frontend/tests/e2e/connected.spec.ts`, `frontend/tests/e2e/visual.spec.ts`, `frontend/tests/performance.mjs`, `docs/v2/API_CONTRACTS.md`, `docs/v2/COMPATIBILITY.md`, `docs/v2/DESIGN_SYSTEM.md`, `docs/v2/FEATURE_MATRIX.md`, `docs/v2/FRONTEND_ARCHITECTURE.md`, `docs/v2/FRONTEND_PERFORMANCE.md`, `docs/v2/FRONTEND_ACCESSIBILITY.md`, `docs/v2/FRONTEND_USER_GUIDE.md`, `docs/v2/TECHNICAL_DEBT.md`, `docs/v2/PHASE_4_PLAN.md`, `docs/v2/PHASE_3_FINAL_REPORT.md`, the report, tracker, progress log, publication allowlist and manifest.
- 1,874 Python cases passed with 0 failures, errors or skips. The 1,866 baseline identities and all eight new tests were present. 11 Vitest cases passed. The same 15 Playwright tests passed in Chromium, Firefox and WebKit. Real connected journeys used Chromium. The final connected layout matrix passed 198 checks, 36 axe scans and 48 native zoom checks.
- At 500 synthetic listings the connected overview measured 79.4 ms median before adding an assisted record, and filtered search 79.4 ms. The demonstration desktop dashboard moved from 367.05 to 359.35 ms versus 3B. Mobile moved from 331.40 to 345.45 ms. Initial JS transfer grew 2,711 bytes. See the performance report for costs and methodology.
- No real provider, live operation, persistent migration or deployment was tested. Physical device, assistive technology, production data and hosted multi-user behavior remain unverified. Windows blocked the standard test port so the private harness used other loopback ports. The reviewed release is local only. Stop before Phase 4.
- Next step · Stop before Phase 4.
