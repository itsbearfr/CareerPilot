# Phase 3A local checkpoint · Aurora

The starting checkout was clean on careerpilot-v2 at
4f5bb3f8048ddfef6759db74e567f1220b068465. This milestone implements the
approved [Vue architecture](FRONTEND_ARCHITECTURE.md) and
[Aurora design system](DESIGN_SYSTEM.md). The scope ends here.

## Delivered

- A responsive, themeable Vue 3 dashboard with sidebar, mobile drawer,
  original artwork, keyboard search and contextual assistant. Overview
  derives 12 matches, two deadlines, one interview and two pending actions
  from a fictional June 8, 2026 session for Alex Morgan.
- Five hundred synthetic opportunities, three recommendations, skill and
  work-mode filtering, pagination, details, bookmark toggles, a two-day
  calendar and application activity. Assistant replies use fixed rules.
  Drafts are unsent text previews. Profile details and settings are local.
- Independent Vite preview and an optional compiled mount on the existing
  FastAPI profiles demo. See the [PowerShell guide](FRONTEND_ARCHITECTURE.md)
  for the build, inspection, authenticated launch and rollback procedures.
- The [frontend baseline](FRONTEND_PERFORMANCE.md) measures the production
  build under a separate synthetic workload.

## Change inventory

| Location | Change |
| --- | --- |
| frontend/ | New client, lockfile, strict TS and build configuration, component and browser tests, benchmark and license notices |
| backend/app/dashboard/api.py and aurora.py | Default-off simulation guard, existing session boundary and built asset mount |
| backend/tests/test_aurora_host.py | Two new host regression cases independent of Node or a prebuilt dashboard |
| scripts/profiles_demo.py | Explicit --aurora switch and same-browser launch hint |
| ARCHITECTURE.md and docs/v2 | Architecture decision, system guide, performance, checkpoint, plans and progress |
| .dockerignore, config/publication_allowlist.json and RELEASE_MANIFEST.json | Frontend excluded from existing image contexts, reviewed source included by path and hash |

## Verification

| Check | Result |
| --- | --- |
| Python 3.11 and locked environment | Ruff passed across backend and scripts. 17 targeted tests passed. |
| Full pytest | 1,861 passed in 986.00 seconds. Zero failures, errors, skips or deselections. One existing Starlette warning about the httpx TestClient adapter. |
| Phase 2 preservation | Collected node IDs and JUnit class/name multiplicities independently retained all 1,859 cases. Two added. Targeted results overlap the full run. |
| Frontend tooling | Clean offline npm ci with lifecycle scripts disabled, strict vue-tsc, production build, ESLint with zero warnings and Prettier check passed. |
| Vitest | Nine passes in two files covering component behavior, literal text, catalogue consistency, state and responses. |
| Playwright | Eight passes in Chromium on production preview. Eleven axe analyses found zero violations across desktop and mobile views. |
| Authenticated smoke | Fresh disposable PostgreSQL 17.12 and the real profiles demo launcher. Private login, legacy workspace, /v2/, details, assistant, draft, search, return to legacy My profile. No page errors or CSP violations. |

Tests exercised theme and rail persistence, keyboard focus and shortcuts, a touch
drawer, reduced motion, search and filters, save and unsave, empty results,
catalogue delay and retry after failure, role context, draft preview, conversation
clearing and request isolation. Host tests cover disabled and missing builds,
legacy HTML parity, access before login, session expiry, host and origin rejection,
asset traversal, CSP and the production and campaign guards.

Earlier browser checks caught Enter activating the replacement dialog's close
control, mismatches between visible and accessible names and a skipped heading
level in results. These were corrected and the entire browser suite rerun.
Vue Router's session scroll map was checked separately from display preferences.
The automated scans supplement keyboard tests. Screen-reader, physical mobile
and non-Chromium testing remain outstanding.

## Visual review and evidence

Playwright captured 1440 × 900, 1280 × 720, 1024 × 768, 768 × 1024, 390 × 844,
360 × 800 and 320 × 700. An additional 551 × 740 check covered the prompt wrap
boundary. Reviewed spacing, labels, contrast, clipping, focus and navigation.
Adjusted the ribbon's highlights and clearance, balanced the phone summary,
aligned narrow match badges and arranged intermediate-width prompts in pairs.
No horizontal page overflow was detected at the captured sizes.

Ignored private/phase3a/screens contains desktop-dark.png, desktop-light.png,
collapsed.png, dashboard-390.png, opportunity.png, assistant.png, search.png
and the other viewport captures. The benchmark writes private/phase3a/performance.json.
No screenshot, generated bundle, local launcher, browser binary, node_modules
or test output belongs in the release.

## Compatibility and boundaries

Legacy assets and launch defaults remain intact. Python runs without Node.
The authentication middleware still owns loopback, session, origin and CSP
checks. PostgreSQL, SQLAlchemy, Alembic, n8n, workers and Gmail OAuth are unchanged.
No production migration or execution setting was applied. Both PostgreSQL
test clusters and the smoke database used temporary, isolated infrastructure.

Existing identity, ranking, saved data, onboarding, revisions, verified facts,
conversation history and typed-chat consent remain in their established paths.
No campaign track, approval hash, grant, budget reservation, STOP control,
contact window, day policy, outbox, reconciliation, advisory lock, lease or
uncertain-outcome hold was changed. The demo has no execution authority, live
inference, provider access, approval mutation or submission path. The synthetic
catalogue and conversation reset on reload. The proposed [Phase 3B work](PHASE_3B_PLAN.md)
requires separate selection. No push, merge, deployment or schedule activation.
