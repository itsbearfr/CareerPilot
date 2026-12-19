# Phase 3H · Frontend integration and verification

Starting checkpoint 7b4ac431f15b337154b28f860e2fe3939b18db9b on careerpilot-v2.

Hardened the session boundary, fixed stale search invalidation during assistant writes, adjusted keyboard and confirmation controls and verified the complete local interface. The release keeps the original local host opt-in and uses the existing session and authorization boundaries.

## Corrections and retests

- A draft created from Discover could succeed before a broad query refresh replayed the old search version. Reproduced a successful draft followed by a 409. Refreshing the conversation and the overview lets the versioned search key advance once. Added a regression test and replayed the connected journey.
- A 401 now dismisses active content and clears the in-memory cache, version selection, conversation and composition state. An interrupted bookmark produces a recovery message. A reload performs no retry of the mutation. Added an expiry test that checks markup escaping, no private browser storage and a single write attempt.
- Accessibility scans caught a second banner in the nonmodal dock. The toolbar is now an ordinary container. WebKit initially missed the skip link when tabbing and did not return focus to the profile button after a pointer-opened modal. Added explicit tab targets and established the return target. The shortcut test now waits for the connected UI. Reran all three engines.
- The application status locator now checks the exact held card label and its no-retry warning separately from the new filter and column headings. Long strings and a long description are tested at 320px. Confirmation checkboxes are aligned with the label and a larger clickable area.

## Verification scope

Windows, Python 3.11, PostgreSQL 17.12, Node 24.14.1, npm 11.11.0 and locked packages. The full Python run took 705.27 seconds with one Starlette TestClient deprecation warning. Compared both collected node IDs and JUnit class/name multisets with the saved Phase 3B results. Targeted milestone runs overlap this set and are excluded from totals. No separate component runner was counted. The installed Vitest suite has three files. Vue workflows also ran in actual browsers.

The existing offline workspace language check passed. Ruff passed for backend and scripts, uv found 77 compatible installed packages, npm ls completed, and both tracked PowerShell scripts parsed. TypeScript, ESLint, Prettier and the production build passed. The local checkpoint uses an explicit publication list, SHA-256 checks, staged-content scans and Git whitespace checks. The local publication audit must pass before commit.

The screen inventory includes all eight hash routes, sidebar and drawer, search and notification dialogs, role details, saved filters, comparison, company drilldown, board and list, manual transition dialog, calendar forms, profile and résumé workflows, settings and three assistant presentations. Review combined source inspection with automated scenarios. This is not an exhaustive proof of all input combinations. Original readiness, approvals and evidence checks remain available at /.

## Local evidence

Under private/phase3-final use review-one through review-four for visual summaries. Individual PNGs include dashboard, dashboard-light, mobile, collapsed, discovery, filters, details, comparison, companies, board, applications, application-record, calendar, calendar-mobile, profile, onboard-upload, resume, resume-mobile, history, settings, assistant-docked, assistant-full, assistant-mobile, draft, journey-draft, empty, error and expiry. Also inspect matrix.json, axe.json, zoom.json, connected-perf.json and the demo benchmark files. No screenshots, runtime binaries or personal workspace files are part of the release.

Detailed results are in [the final report](PHASE_3_FINAL_REPORT.md), [accessibility review](FRONTEND_ACCESSIBILITY.md), [performance report](FRONTEND_PERFORMANCE.md) and [user guide](FRONTEND_USER_GUIDE.md).

## Verification

1,874 Python cases passed with 0 failures, errors or skips. The 1,866 baseline identities and all eight new tests were present. 11 Vitest cases passed. The same 15 Playwright tests passed in Chromium, Firefox and WebKit. Real connected journeys used Chromium. The final connected layout matrix passed 198 checks, 36 axe scans and 48 native zoom checks.

At 500 synthetic listings the connected overview measured 79.4 ms median before adding an assisted record, and filtered search 79.4 ms. The demonstration desktop dashboard moved from 367.05 to 359.35 ms versus 3B. Mobile moved from 331.40 to 345.45 ms. Initial JS transfer grew 2,711 bytes. See the performance report for costs and methodology.

## Scope and recovery

No real provider, live operation, persistent migration or deployment was tested. Physical device, assistive technology, production data and hosted multi-user behavior remain unverified. Windows blocked the standard test port so the private harness used other loopback ports. The reviewed release is local only. Stop before Phase 4.

Use the original launcher without --aurora-connected to disable Aurora.
Existing local records remain intact. No operational migration or live action.
See the [execution tracker](PHASE_3_EXECUTION_TRACKER.md) for file inventory and checkpoint order.
