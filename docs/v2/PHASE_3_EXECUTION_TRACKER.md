# Phase 3 local execution tracker

Branch careerpilot-v2. Parent 073330f631c12bab90c27ddddc1417cc0559ae87.
The user authorized 3C through 3H in order with a checkpoint after each.
All work uses the local simulation flag, one authenticated workspace and disposable tests.
No Phase 4 implementation. The reports below supply the detailed coverage matrix.

| Requirement | Existing implementation | Missing functionality and planned change | Acceptance | Status | Limits |
| --- | --- | --- | --- | --- | --- |
| 3C.1–4 Home | Timezone, agenda, recommendations, actions | Add priority ordering, freshness, activity and manual refresh | New, incomplete and returning profiles, day boundaries, holds, mobile and counts | Verified locally | No live feeds |
| 3D.1–6 Discover | Versioned search and bookmarks | Add filters, views, details, comparison, companies and saved searches | 500+ listings, conflicts, restore and keyboard | In progress | No crawling |
| 3E.1–4 Tracking | Read-only assisted records and agenda | Audit transitions, implement board, evidence, manual changes and monthly calendar | Conflict, rollback, holds, dates and keyboard | Pending | No submission |
| 3F.1–6 Candidate | Profile API and original editor | Add onboarding, facts, history, preferences, documents and settings | Upload, reject, restore and stale edits | Pending | Local documents only |
| 3G.1–5 Assistant | Stored conversations and separate demo | Share a thread across quick, docked and full modes | Restore, context, drafts, unavailable provider, unsafe content | Pending | No activation |
| 3H.1–9 Verification | 3B regression baseline | Exercise workflows, accessibility, performance and release checks | Full identity comparison and local audit | Pending | Browser support measured locally |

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
