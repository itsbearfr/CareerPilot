# CareerPilot V2 · Phase 3 local handoff

Aurora now connects the dashboard, discovery, assisted tracker, calendar, candidate workspace and local assistant to the existing FastAPI application. The connected mount remains opt-in. Launching Vite alone shows synthetic demonstration data. The original interface and execution safeguards remain available.

## Local checkpoints

| Phase | Scope | Commit |
| --- | --- | --- |
| 3B baseline | Existing authenticated snapshot and local adapter | 073330f631c12bab90c27ddddc1417cc0559ae87 |
| [3C](PHASE_3C_REPORT.md) | Dashboard, daily priorities and activity | 583ee591158a1842dd7d1240deb8568a9a923ead |
| [3D](PHASE_3D_REPORT.md) | Discover, compare, companies and saved configurations | be41328e3fcf48cc4e163c19b0d046c1da429c9b |
| [3E](PHASE_3E_REPORT.md) | Assisted board, history, manual outcomes and calendar | 68b76578b4a47c015bb5b3c9c025559406eba7ed |
| [3F](PHASE_3F_REPORT.md) | Onboarding, profile, documents and preferences | c6b3769a037c41b1826aafc7495148ecf68e072a |
| [3G](PHASE_3G_REPORT.md) | Shared context and assistant views | 7b4ac431f15b337154b28f860e2fe3939b18db9b |
| [3H](PHASE_3H_REPORT.md) | Integration, hardening and verification | The commit introducing this report on careerpilot-v2 |

Use `git log -1 --format=%H --diff-filter=A -- docs/v2/PHASE_3_FINAL_REPORT.md` to resolve the last hash. See the [execution tracker](PHASE_3_EXECUTION_TRACKER.md) for starting commits, affected files and acceptance evidence. The inventory below includes the shared allowlist, manifest and logs.

## How the pieces fit

[Frontend and backend diagrams](FRONTEND_ARCHITECTURE.md) describe route ownership, session handling, selector state and data flow. See [API contracts](API_CONTRACTS.md), [feature status](FEATURE_MATRIX.md), [design patterns](DESIGN_SYSTEM.md), [compatibility](COMPATIBILITY.md) and [launch and acceptance instructions](FRONTEND_USER_GUIDE.md).

## Journey results

| Scenario | Verified behavior | Scope |
| --- | --- | --- |
| 1. New user | Blank session, explicit read-only example, synthetic DOCX, two proposals, one accepted and one rejected, reviewed base, preference, completion, discovery, save and reload | Chromium, disposable PostgreSQL |
| 2. Search to draft | Filter listings, compare, inspect requirements, select a role, ask about evidence and review a draft without sending | Chromium, local tools |
| 3. Application and calendar | Open a synthetic record, cancel a drag, confirm a keyboard-opened assessment update with a note, inspect history, add and view a local event | Existing assisted fixture only |
| 4. Profile history | Propose and confirm a change, preview earlier state, restore as a new revision and verify history and availability | Disposable profile store |
| 5. Conversation continuity | Switch modes and roles, clear context, rename, create and delete local threads, reload and restore | One shared bounded log |
| 6. Expiry | Clear cookie, verify rejected write and protected read, remove active private UI and sign in through the launcher | Actual local session |
| 7. Interruption | Abort the bookmark request, show recovery and reload with exactly one attempted write | Synthetic browser fault |
| 8. Disabled integrations | Review disconnected readiness and unavailable inference. No live activity or send claim | Local simulation |
| 9. Original interface | Launch and authenticate through the original workspace. Retain existing browser, language and regression cases | No real operator login or external action |
| 10. Restrictions | Block a typed send with STOP, render held cases without mutation forms and preserve controlled approval, budget and uncertain-result tests | Controlled fixtures and existing tests |

The journeys are composed from focused browser flows and service cases. Controlled restrictions do not constitute live provider verification.

## Measured verification

1,874 Python cases passed with 0 failures, errors or skips. The 1,866 baseline identities and all eight new tests were present. 11 Vitest cases passed. The same 15 Playwright tests passed in Chromium, Firefox and WebKit. Real connected journeys used Chromium. The final connected layout matrix passed 198 checks, 36 axe scans and 48 native zoom checks.

At 500 synthetic listings the connected overview measured 79.4 ms median before adding an assisted record, and filtered search 79.4 ms. The demonstration desktop dashboard moved from 367.05 to 359.35 ms versus 3B. Mobile moved from 331.40 to 345.45 ms. Initial JS transfer grew 2,711 bytes. See the performance report for costs and methodology.

The same scenarios on different engines are compatibility runs. Do not sum targeted tests into the full result. See [3H findings](PHASE_3H_REPORT.md), [performance and regressions](FRONTEND_PERFORMANCE.md) and [accessibility](FRONTEND_ACCESSIBILITY.md). Evidence remains local under private/phase3-final. The stored Python identity reference and full report are under private/phase2/bfull and private/phase2/phase3hfull.

## Remaining work and rollback

No real provider, live operation, persistent migration or deployment was tested. Physical device, assistive technology, production data and hosted multi-user behavior remain unverified. Windows blocked the standard test port so the private harness used other loopback ports. The reviewed release is local only. Stop before Phase 4.

[Technical debt](TECHNICAL_DEBT.md) records the gaps. Live Gmail, calendar, AI, outreach and submission providers have no new authorization. They would require separate configuration, provider-specific consent and applicable execution controls. None is needed to use the local features. Do not infer real delivery from a draft, a reported stage or a setting.

For rollback, use the original host without Aurora flags and preserve all existing records. No deployment, merge, push, real communication, external application, production migration or schedule activation occurred. The original operator worktree was not edited. The [Phase 4 plan](PHASE_4_PLAN.md) records readiness only. No Phase 4 implementation.

## File inventory

### Added

- `backend/app/dashboard/aurora_assistant.py`
- `backend/app/dashboard/aurora_discovery.py`
- `backend/app/dashboard/aurora_home.py`
- `backend/app/dashboard/aurora_tracking.py`
- `backend/tests/test_aurora_phase3.py`
- `docs/v2/FRONTEND_ACCESSIBILITY.md`
- `docs/v2/FRONTEND_USER_GUIDE.md`
- `docs/v2/PHASE_3C_REPORT.md`
- `docs/v2/PHASE_3D_REPORT.md`
- `docs/v2/PHASE_3E_REPORT.md`
- `docs/v2/PHASE_3F_REPORT.md`
- `docs/v2/PHASE_3G_REPORT.md`
- `docs/v2/PHASE_3H_REPORT.md`
- `docs/v2/PHASE_3_EXECUTION_TRACKER.md`
- `docs/v2/PHASE_3_FINAL_REPORT.md`
- `docs/v2/PHASE_4_PLAN.md`
- `frontend/src/features/assistant/ConversationPanel.vue`
- `frontend/src/features/assistant/LocalMessage.vue`
- `frontend/src/features/assistant/conversation.css`
- `frontend/src/features/opportunities/CompaniesPage.vue`
- `frontend/src/features/opportunities/CompareRoles.vue`
- `frontend/src/features/opportunities/DiscoveryFilters.vue`
- `frontend/src/features/overview/DailyBrief.vue`
- `frontend/src/features/planner/ApplicationsBoard.vue`
- `frontend/src/features/planner/WorkspaceCalendar.vue`
- `frontend/src/features/profile/FactEditor.vue`
- `frontend/src/features/profile/ProfileHistory.vue`
- `frontend/src/features/profile/ProfilePage.vue`
- `frontend/src/features/profile/ProfilePreferences.vue`
- `frontend/src/features/profile/ResumeReview.vue`
- `frontend/src/features/profile/SettingsPage.vue`
- `frontend/src/features/profile/types.ts`
- `frontend/src/stores/conversation.ts`

### Modified

- `RELEASE_MANIFEST.json`
- `backend/app/dashboard/aurora_data.py`
- `backend/app/opportunities/search.py`
- `config/publication_allowlist.json`
- `docs/v2/API_CONTRACTS.md`
- `docs/v2/COMPATIBILITY.md`
- `docs/v2/DESIGN_SYSTEM.md`
- `docs/v2/FEATURE_MATRIX.md`
- `docs/v2/FRONTEND_ARCHITECTURE.md`
- `docs/v2/FRONTEND_PERFORMANCE.md`
- `docs/v2/PROGRESS.md`
- `docs/v2/TECHNICAL_DEBT.md`
- `frontend/eslint.config.js`
- `frontend/playwright.config.ts`
- `frontend/src/api/local.ts`
- `frontend/src/features/opportunities/LocalSearch.vue`
- `frontend/src/features/opportunities/OpportunityCard.vue`
- `frontend/src/features/opportunities/SearchPage.vue`
- `frontend/src/features/overview/LocalCommand.vue`
- `frontend/src/features/overview/OverviewPage.vue`
- `frontend/src/features/planner/PlannerPage.vue`
- `frontend/src/layouts/AppShell.vue`
- `frontend/src/layouts/Panels.vue`
- `frontend/src/layouts/Sidebar.vue`
- `frontend/src/main.ts`
- `frontend/src/router.ts`
- `frontend/src/stores/workspace.ts`
- `frontend/src/styles/workspace.css`
- `frontend/src/types/demo.ts`
- `frontend/src/types/local.ts`
- `frontend/tests/e2e/connected.spec.ts`
- `frontend/tests/e2e/visual.spec.ts`
- `frontend/tests/performance.mjs`
