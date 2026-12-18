# Aurora frontend architecture

## Decision and scope

The approved Phase 3A change replaces the Next.js proposal with a Vue 3 single-page
client built by Vite. FastAPI remains the only application backend. Node is a build
and test dependency of the isolated frontend. No new Python package, persistent
table, API mutation, credential, scheduled task or hosted entry point is required.
[Current architecture](CURRENT_ARCHITECTURE.md) describes the established modes.

## Run the synthetic application

Use PowerShell from the V2 checkout. The reference environment used Node 24.14.1
and npm 11.11.0. A clean install uses the reviewed lockfile with lifecycle scripts
disabled. The local preview serves the built application until Ctrl+C.

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2\frontend'
npm ci --ignore-scripts --no-audit --no-fund
npm run build
npm run preview
```

Open **http://127.0.0.1:4173/v2/** in a browser. The default route is Overview.
Use Ctrl+K to find Vertex, press Enter, ask about fit, then preview an enquiry.
Escape closes the panel. Try / on Overview, change the theme, or filter Discover
by Python. Reload to reset the in-memory session. Use synthetic inputs only.

For source development, `npm run dev` binds 127.0.0.1:5173 with the same /v2/
base. Both Vite servers pin the loopback address and port. Keep them local and
separate from operator sessions. They have no proxy, private env directory or
API integration. Use an isolated browser profile for local development.

## Optional FastAPI path

Build first. Use an isolated Python 3.11 environment with the locked assistant
dependencies. Provision an **empty, dedicated, disposable** database and set
TEST_DATABASE_URL following [the Phase 0 guide](REGRESSION_BASELINE.md).
Use a clean checkout without a .env file. Never reuse a production database or
share this database with regression runners. For the first run only, use

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2'
& .\.venv\Scripts\python.exe .\scripts\profiles_demo.py --initialize-disposable --serve --aurora
```

Open the generated private/profile-demo/OPEN.html on this machine and sign in
through the existing launcher. In that browser visit **http://127.0.0.1:8017/v2/**.
The legacy workspace is still at /. Keep the file, its URL and cookies private.
For an already initialized disposable demo, omit --initialize-disposable.
Stop with Ctrl+C. Restart without --aurora to remove the optional mount.
[Onboarding](ONBOARDING.md) covers the separate profile workflow.

The dashboard factory rejects the switch on production review and campaign
hosts. When enabled, it requires an existing build with index.html and assets/
under frontend/dist. Only /v2, /v2/ and /v2/assets are added. The existing
loopback Host, same-origin writes, cp_local session, expiry, CSP and no-store
rules still apply. The private launcher stays outside the bundle. The app
neither parses a login fragment nor reads cookies. Hash routes need no fallback
for arbitrary server paths. Asset loading after session expiry requires a valid
login and reload. The synthetic application has no access path to saved profile
data through its adapter. Only use locally trusted builds on this origin.

## Code map

| Inside frontend | Responsibility |
| --- | --- |
| src/main.ts and src/router.ts | Vue Composition API, app plugins, hash history, titles and lazy feature routes |
| src/layouts | AppShell, desktop rail, modal navigation drawer, keyboard handling and lazily loaded panels |
| src/components and src/components/ui | Original marks, appearance controls, native modal, states, badge and the adapted shadcn-vue Button |
| src/styles and src/utils | [Design tokens](DESIGN_SYSTEM.md), responsive styles and class composition |
| src/api/demo.ts and src/fixtures | Dynamic module read and a single fixed, fictional 500-role catalogue |
| src/types and src/composables | Demo types and validated appearance preferences |
| src/stores/workspace.ts | Pinia selection, toast, sample bookmarks, notification indicator and conversation |
| src/features/overview | Derived counts, recommendations and one-shot decorative Canvas |
| src/features/opportunities | Reusable cards, shared search text cache, local filters and eight-item pagination |
| src/features/planner | Calendar and Applications projections from linked sample events |
| src/features/assistant | Command bar, contextual panel and bounded input to deterministic responses |
| tests | Vitest components and logic, Playwright interactions, axe checks, screenshot capture and production benchmark |

One Vue Query key holds the immutable demo for the document lifetime. A load
failure gives an explicit retry that reloads the document to clear failed module
imports. Saved IDs, selected roles and chat never enter a backend, browser
history or persistent store. The only app-owned storage values are aurora:theme
and aurora:collapsed. Vue Router also manages scroll positions in session storage.
There are no tracking scripts, remote fonts, raw HTML renderers or public model
calls. No synthetic score, approval, draft or event is submission evidence.

## Locked versions

The package lock is authoritative, including platform-specific optional packages.

| Area | Versions |
| --- | --- |
| Runtime | Vue 3.5.48, Vue Router 5.7.5, Pinia 4.1.1, TanStack Vue Query 5.108.8 |
| Build | Vite 8.4.4, plugin-vue 6.1.2, TypeScript 5.9.3, vue-tsc 3.4.3, Node types 24.19.5 |
| Design | Tailwind CSS and Vite plugin 4.3.5, @lucide/vue 1.94.0, motion-v 2.14.1, reka-ui 2.12.0 |
| Button | shadcn-vue New York v4 source, class-variance-authority 0.7.1, clsx 2.1.1, tailwind-merge 3.7.3 |
| Checks | ESLint 10.17.0, @eslint/js 10.0.1, eslint-plugin-vue 10.13.0, typescript-eslint 8.76.0, Prettier 3.10.3 |
| Tests | Vitest 5.1.2, jsdom 28.1.0, Playwright Test 1.66.1, @axe-core/playwright 4.14.1 |

The shadcn-vue primitive is owned source with local variants and a license in
frontend/THIRD_PARTY_NOTICES.txt. No runtime registry, charting package, WebGL
library, second backend or server-side rendering layer is installed.

## Verify locally

Stop preview before the browser suite or benchmark. Each starts its own preview.
Use a separate Chromium cache for this frontend to avoid changing Python's
Playwright installation.

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2\frontend'
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path (Get-Location) '..\private\phase3a\browsers'
& .\node_modules\.bin\playwright.cmd install --only-shell chromium
npm run test:e2e
npm run benchmark
```

Production timing definitions are in [the separate baseline](FRONTEND_PERFORMANCE.md).
Keep generated builds, browser caches, screenshots and measurements out of Git.
