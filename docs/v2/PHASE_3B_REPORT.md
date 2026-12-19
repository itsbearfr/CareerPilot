# Phase 3B · Local Aurora integration

This checkpoint starts from 81965d6076f264767a90d9d45a07f338978a787b.
The user selected backend integration first and targeted Aurora refinements.
The connected path is opt-in on a local simulation host with candidate
profiles enabled. It has one operator and one type of write, saving or
removing a bookmark. Production review and campaign hosts reject it.

## Run locally

Use the existing locked Python 3.11 environment and local Node toolchain.
In PowerShell, build once in the V2 checkout or after a client change.

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2\frontend'
npm ci --ignore-scripts --no-audit --no-fund
npm run build
Set-Location -LiteralPath 'D:\CareerPilot-V2'
```

For the profile host use a **new empty disposable** database with
TEST_DATABASE_URL and the marker in [the Phase 0 setup](REGRESSION_BASELINE.md).
Keep it separate from test runners and operator data. Use a clean checkout
without a .env file. For the first run only, use

```powershell
& .\.venv\Scripts\python.exe .\scripts\profiles_demo.py --initialize-disposable --serve --aurora-connected
```

For subsequent sessions on the initialized disposable database use

```powershell
& .\.venv\Scripts\python.exe .\scripts\profiles_demo.py --serve --aurora-connected
```

Open private/profile-demo/OPEN.html locally and follow the sign-in link.
Visit **http://127.0.0.1:8017/v2/** in the same browser. Check the **Local**
label. The profile host deliberately starts with an empty catalogue in
connected mode. Create or review a local profile at / using My profile,
then return to /v2/. Confirmed facts and the configured timezone should
appear. A demo profile will not populate the connected identity.

For a separately provisioned local MVP simulation with profiles and a
captured catalogue, use its own environment and isolated careerpilot_mvp_test
database. From its checkout use

```powershell
& .\.venv\Scripts\python.exe .\scripts\local_mvp.py --profiles --aurora-connected --serve
```

Use its printed private launcher, then append /v2/ to that loopback origin.
It loads the existing local catalogue if available. Opening Aurora requires
no import, public research or live provider request. This alternative launcher
was reviewed in source. The browser run used the profile host.

Keep launch files, tokens, cookies and local data private. Stop a test host
with Ctrl+C. Omit --aurora-connected on its next start to remove both the
mount and the three adapter routes. Saved keys remain in the existing
planning store. The original workspace, profile controls and consent paths
remain at /. The separate profiles_demo.py --serve --aurora path and Vite
preview continue to show synthetic data. See [frontend setup](FRONTEND_ARCHITECTURE.md)
for the standalone demo, version inventory and tests.

## Sources and scope

The [API contract](API_CONTRACTS.md) uses a repeatable-read database snapshot
and the host's in-memory catalogue. Summary and record views share the same
server timestamp, timezone and identifiers. The foreground refresh interval
is one minute. The as-of label identifies the last snapshot, including at
a local date boundary.

| UI | Source and scope |
| --- | --- |
| Greeting, date and profile | Active confirmed or verified non-demo name, onboarding state and revision. The configured IANA timezone drives the greeting and day, with UTC when there is no connected profile. An absent name yields a neutral greeting. |
| Overview and Discover | Active relevant undismissed non-fixture roles, with existing profile preference admission and ranking. The count covers the full active result. Overview shows the first three. Discover pages by eight. No claim of newness. |
| Details and tags | Track-specific alignment score when recorded, source observation time when available, and confirmed skills found in the title or description. Missing scores and due dates stay absent. The default track is summer_2027 when none is selected. |
| Saved | Relevant undismissed saved keys in the available non-fixture catalogue, independent of current preference admission. A search narrows the result count. |
| Today and Calendar | Timezone-aware recorded interview, deadline and assessment IDs, deduplicated and sorted. Today spans the entire local calendar day. Earlier entries are marked. Calendar includes later dates. Application status does not schedule a meeting. |
| Outstanding actions | All currently open review items in this projection, regardless of day. Pending exact approvals, draft reviews, information or package confirmations, and verification holds have separate labels. A linked assisted case supersedes its preparation package. |
| Applications | Recorded assisted cases excluding synthetic demo packages. Status and last update are read-only. Verification holds require reconciliation in the original workflow. |
| Settings and assistant | Appearance choices stay local. Profile changes and existing conversation controls remain in the original workspace. Local quick commands search the catalogue. The standalone assistant retains contextual sample replies and draft previews. |

Connected bookmarks require a server acknowledgement, planning version
checks and the existing audit trail. The client offers recovery by reloading
state. It never automatically replays an uncertain write. No change to
approvals, budgets, leases, contact windows, weekday or all-days policies,
STOP, outbox, submission evidence or separately authorized typed chat.

## Visual review

The [design notes](DESIGN_SYSTEM.md) describe the bounded Canvas render,
typography, glass fallback, focus indicators, touch spacing and safe areas.
The same navigation, figure eight, palette, greeting, command bar and
two-column desktop composition remain. At 390px the new edges show less
speckling and the command suggestions still fit two per row. Secondary labels
and badges are easier to distinguish. The disabled demo send control has a
distinct state. Search recovery and bookmark feedback are keyboard accessible.

Ignored evidence under private/phase3b contains 21 before and 31 after
PNGs. Compare before/desktop-dark.png with after/desktop-dark.png, then
desktop-light, collapsed, dashboard-390, opportunity, assistant and search.
Each directory contains eight zoom captures. Additional connected images
are after/connected.png, after/connected-phone.png and
after/host-{100,125,150,200}-{dark,light}.png. All identities, listings and
events in screenshots are test inputs. No private records or launch URLs
belong in screenshots or Git.

## Verification

- Python 3.11 and PostgreSQL 17.12 in disposable clusters. Seven targeted tests
  passed in 5.20 s. The full suite passed 1,866 tests in 618.15 s. Collection
  and result identities retain all 1,861 previous cases and add five. No skips
  or failures. One existing Starlette TestClient deprecation warning for httpx.
- Ruff, strict Vue TypeScript checking, Vite production build, ESLint and
  Prettier checks passed. Eleven Vitest tests passed including ribbon bounds
  and finite completion. Dependencies and lockfiles are unchanged.
- Twelve Playwright tests passed in 19.3 s, including four using controlled
  connected responses. Thirteen axe scans reported no violations across the
  tested views, including both themes. Cases include session expiry, stale
  writes, search retry, keyboard and touch, missing evidence, long names,
  empty data, reduced motion and demo isolation.
- Rendered at 1440 × 900, 1280 × 720, 1024 × 768, 768 × 1024, 551 × 740,
  390 × 844, 360 × 800 and 320 × 700. An isolated Chromium extension applied
  native tab zoom at 100%, 125%, 150% and 200% on a 1440 × 900 viewport for
  both builds and the connected host in both themes. Widths were 1440, 1152,
  960 and 720 CSS pixels. No horizontal page overflow or measured text and
  card width overflow in those dashboard checks.
- A separate browser journey used real loopback FastAPI and PostgreSQL with
  injected synthetic records. It verified sign-in, the empty catalogue, name
  and timezone, role lookup, save, reload, removal, calendar and the original
  profile handoff. No browser errors, non-loopback requests or CSP violations
  were observed. Each test cluster was stopped and removed.
- [Performance comparison](FRONTEND_PERFORMANCE.md) covers both improvements
  and regressions, plus separate connected API timings and SQL counts.

Physical mobile devices, manual screen-reader use, non-Chromium engines,
operator data, live providers and production capacity were outside these
checks. There is no new application board or inline profile editor. The
[assistant compatibility requirements](FRONTEND_ARCHITECTURE.md) reserve
the shared assistant surfaces for Phase 3G and provider work for Phase 6.
No deployment, persistent migration, schedule activation or external action
was performed.
