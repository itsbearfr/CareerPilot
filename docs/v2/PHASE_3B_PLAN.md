# Phase 3B local integration plan

The user selected local backend integration first, with targeted changes to
the existing Aurora design. The [implementation report](PHASE_3B_REPORT.md)
records the delivered scope, data boundaries, verification and open work.
The following proposal is retained as the original handoff.

## Original Phase 3A handoff

Status at the Phase 3A checkpoint is **unstarted**. This document records
possible scope for separate selection. No rollout or live action is authorized.

## Proposed first slice

1. Confirm the target authenticated simulation host and the exact read contracts.
   Inventory Overview, Discover, Saved, Applications, Calendar and the existing
   My profile and settings workflows. Keep the synthetic preview independently usable.
2. Map API results onto typed client views with explicit source time, ownership,
   revision, missing evidence, expiry and error states. Preserve opportunity IDs,
   matching rules, current search semantics, pagination and saved status.
   Keep private responses out of browser storage, build output and logs.
3. Design read-only onboarding and profile handoffs before considering edits.
   Reuse the existing revision, proposal and candidate verification paths. Keep
   the original workspace reachable with its conversation and typed-chat controls.
4. Review each proposed mutation independently. Only the established server
   may enforce authorization, version checks, package hashes, grants, budgets,
   STOP, locks, leases, verification windows, day policies and reconciliation.
   Unknown outcomes stay held. A draft, visit or email cannot establish submission.

## Navigation map

| Destination | Position at handoff |
| --- | --- |
| Overview, Discover, Saved | Interactive samples only. Reconcile identity and paging before considering a real read adapter. |
| AI Assistant | Scripted demo panel. Preserve consent and conversation boundaries on any later integration. |
| Applications, Calendar | Read-only linked demo events. Evaluate existing history and list or board needs separately. |
| Settings and profile | Local appearance and sample details. Current authenticated onboarding remains available in the legacy workspace. |
| Companies, Outreach, Resume Studio, Automations, Analytics | Reserved. Keep hidden until the underlying data, permissions and user journeys are defined and tested. |

## Evidence for an eventual checkpoint

Repeat the existing regression identity comparison, host compatibility and
rollback checks. Add independent keyboard and screen-reader review, real-device
testing and other browser engines. Compare a connected journey with the same
backend workload and SQL counts. Keep [synthetic timings](FRONTEND_PERFORMANCE.md)
separate. Recheck privacy, publication scope and release hashes. Any persistent
migration, deployment, external communication or execution requires its own authority.
