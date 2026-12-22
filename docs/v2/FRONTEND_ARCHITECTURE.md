# Aurora frontend architecture

## Decision and scope

The approved Phase 3A change replaces the Next.js proposal with a Vue 3 single-page
client built by Vite. FastAPI remains the only application backend. Node is a build
and test dependency of the isolated frontend. Phase 3B adds the local profile
adapter and versioned bookmark changes. No new Python package, persistent
table, credential, scheduled task or hosted entry point is required.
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

## Optional FastAPI path for synthetic data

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

## Connected FastAPI path

Use the [local launch instructions](PHASE_3B_REPORT.md) with --aurora-connected.
The server checks for the expected demo marker in the trusted production build
and substitutes the connected marker in its HTML response. This selects the
client adapter. The server authenticates every request independently. Vite
preview always stays synthetic. The optional adapter uses relative same-origin
requests with a 15-second limit, rejects redirects and bypasses HTTP caching.
No profile or token is embedded in the markup. A failed local read never
selects the synthetic catalogue.

The shell holds the snapshot query while mounted. Refresh it after 30 seconds
of staleness on focus or reconnect and every minute in the foreground. Search
uses separate keys for versions, text, mode, scope and page, with cancellation
and 180 ms input debounce. Unused results are evicted. Bookmarks are serialized
in the UI and change only after acknowledgement. A conflict or uncertain write
requires a fresh read, with automatic retries disabled. The original workspace
retains ownership of onboarding, edits, review and conversation controls.

## Code map

| Inside frontend | Responsibility |
| --- | --- |
| src/main.ts and src/router.ts | Vue Composition API, app plugins, hash history, titles and lazy feature routes |
| src/layouts | AppShell, desktop rail, modal navigation drawer, keyboard handling and lazily loaded panels |
| src/components and src/components/ui | Original marks, appearance controls, native modal, states, badge and the adapted shadcn-vue Button |
| src/styles and src/utils | [Design tokens](DESIGN_SYSTEM.md), responsive styles and class composition |
| src/api/demo.ts and src/fixtures | Dynamic module read and a single fixed, fictional 500-role catalogue |
| src/api/local.ts, src/types/local.ts and src/composables/dashboard.ts | Local requests, typed projections, clock formatting, data source selection and refresh |
| src/types and src/composables | Shared view data and validated appearance preferences |
| src/stores/workspace.ts | Pinia selection, toast, versioned bookmarks, notification indicator and sample conversation |
| src/features/overview | Derived counts, recommendations and one-shot decorative Canvas |
| src/features/opportunities | Reusable cards, shared search text cache, local filters and eight-item pagination |
| src/features/planner | Calendar, actions and assisted applications for local and demo views |
| src/features/assistant | Command bar, contextual panel and bounded input to deterministic responses |
| tests | Vitest components and logic, Playwright interactions, axe checks, screenshot capture and production benchmark |

In synthetic mode one Vue Query key holds the immutable demo for the document lifetime. A load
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

The browser suite and benchmark use their own loopback previews on ports 4183 and 4184.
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

## Future assistant compatibility for Phases 3G and 6

Phase 3B keeps scripted conversations inside the standalone demo. In Local
mode the command bar searches the catalogue and the assistant links back to
the existing workspace. The following is a compatibility contract for later
work. No provider or new assistant execution path is enabled.

- The quick command field should open or resume a thread. A docked desktop
  panel should preserve the active page. A full-screen assistant workspace
  should provide history, longer reviews and accessible navigation. On mobile,
  a sheet should respect the keyboard and safe areas, restore focus on close
  and expand for a draft review.
- Use one server-owned conversation identity and ordered history across those
  surfaces. Bind transient UI state to that identity and the authenticated
  operator. Changing surface must preserve the selected opportunity and unsent
  input without dispatching it. Reconcile revisions on reconnect, clear transient
  private state on logout and keep messages out of URLs, logs and browser storage.
- Resolve each contextual reference by stable opportunity key, track, source
  time and applicable profile revision. Recheck stale or missing evidence.
  Keep private prompts, profiles, CVs and correspondence out of public research.
  Existing independent typed-chat authorization remains in force.
- Show draft previews with review state, supporting facts, intended destination
  and exact version or digest. Keep editing, approval and sending separate.
  Require explicit action approval for the exact content, destination and scope.
  Invalidate approval after edits. The existing server enforces STOP, grants,
  contact verification windows, both weekday policies, budgets, leases and
  outbox reconciliation. Unknown outcomes stay held. A preview or conversation
  cannot establish submission.
- In 3G test thread continuity, keyboard focus, contextual references and consent
  across all four surfaces. Leave any separately approved provider integration
  to Phase 6.

## Phase 3H local architecture

The opt-in host supplies the mode in its HTML. Vite preview alone is a demonstration.
The legacy interface at / remains the sign-in point and owns the original workflows.

```mermaid
flowchart TD
    Main[Vue 3 and Vue Router] --> Shell[AppShell and Sidebar]
    Shell --> Home[OverviewPage and DailyBrief]
    Shell --> Find[Discovery, Saved, Companies and comparison]
    Shell --> Track[PlannerPage, ApplicationsBoard and WorkspaceCalendar]
    Shell --> Candidate[ProfilePage, fact and preference editors, review, history and Settings]
    Shell --> Chat[LocalCommand and ConversationPanel]
    Shell --> Panels[Shared search, notification and detail dialogs]
    Chat --> Thread[Pinia conversation selection and composer]
    Home & Find & Track & Candidate & Chat & Panels --> Query[TanStack Vue Query]
    Query --> Adapter[Same-origin local adapter]
    Query --> Demo[Explicit synthetic catalogue]
```

Overview is eager. The feature routes, panels, assistant views and synthetic catalogue are separate imports. The read-only example inside onboarding requires explicit selection. Server results stay in Vue Query. Pinia holds selection, transient input, display flags, version stamps and the saved ID index. Filters and comparison selection are component-local. History and the selected résumé are server-owned. Only display choices persist in browser storage. Route query parameters are limited to non-private work mode and view choices generated by discovery.

```mermaid
flowchart LR
    Launcher[Private loopback launcher] --> Auth[Existing authenticated FastAPI host]
    Adapter[Vue local client] --> Auth
    Auth --> Snapshot[Aurora data router]
    Auth --> Profile[Existing profile and document APIs]
    Auth --> Planning[Existing workflow endpoint]
    Snapshot --> Query[Catalogue projections and matching]
    Snapshot --> Assisted[Assisted records and manual reporting]
    Snapshot --> Local[Local assistant projection]
    Local --> History[Workspace and shared conversation history]
    Profile & Planning & Assisted & History --> Pg[(PostgreSQL)]
    Profile --> Files[Private document store]
```

The server retains the session cookie, origin checks, CSP, same-origin requests, no-store responses and the existing single-operator authority model. Aurora is available only on a permitted local host with profiles enabled. A failed read cannot select the demo adapter. A 401 clears the query cache, dismisses dialogs, resets conversation and workspace selection, and removes the active record tree. A page restored from the back-forward cache reloads. There is no background transport that sends drafts. Search includes the current version in its cache key. An assistant write refreshes the overview and conversation first, allowing search to re-key without replaying obsolete versions.

Quick questions, the width-adjustable nonmodal dock, the full conversation dialog and mobile view use one thread. Record references have a kind and key. The server resolves labels and verifies the revision before a new turn. Closing and reopening in one tab preserves selection. After reload, choose a conversation from History. Local responses are nonstreaming, escaped and limited to stored evidence and existing read tools. A future provider must preserve the same selection and history, separate typed-chat consent, context minimization, source review, exact preview, explicit approval and independent execution gates. This phase introduces no provider run, new model or new grant.

## R2A · Session changes

The optional verified host supplies the connected document with an opaque session scope. A workspace switch uses a fresh document and cache. The transport aborts expired work and checks current membership after buffered responses. The shell clears the conversation, selection, saved keys and query cache on expiry. Focus and visibility changes recheck the host. The host handles sign-out. See [browser evidence](R2A_WORKSPACE_OWNERSHIP.md).

## R6 · Shared conversation and tool outcomes

LocalCommand and selected opportunities open the same connected ConversationPanel. The compact view, expanded workspace and mobile dialog share the conversation store. LocalMessage renders escaped text, verified source details, draft metadata and server-reported tool outcomes. Collapsed groups and evidence hydrate on expansion so excluded rows do not appear in the initial matches. No listing HTML, provider links, remote images or generated navigation targets are executed. Review links use a fixed map to existing Aurora screens. Choosing one closes the panel and retains the thread. An explicit action in the owning screen is still required.

The panel assigns operation IDs, aborts stale requests, signals server cancellation for an active ask and rechecks history. An aborted browser request can race a successful commit. A late reply cannot choose another thread. Workspace expiry clears private UI state. The assistant keeps the existing focus, keyboard, theme, reduced motion and mobile paths. The synthetic demo remains separate. See [conversation behavior](R6A_CONVERSATIONAL_ASSISTANT.md) and [local checks and rollback](R6B_ASSISTANT_EVALUATION.md).
