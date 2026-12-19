# Phase 3E · Assisted application tracking and calendar

Starting checkpoint be41328e3fcf48cc4e163c19b0d046c1da429c9b on careerpilot-v2.

Added a stage board, list, filters, keyboard and drag confirmation, evidence timeline, month view and manual event form.

## Application state audit

The assisted service in app/applications/assisted.py owns user reports and append-only history. The sandbox service rejects assisted rows. The board exposes actual status labels from Application. It never treats an outreach message, saved listing, draft, or review as a submitted application.

| Recorded state | Manual change in Aurora |
| --- | --- |
| discovered, evaluating, eligible, ineligible, needs_information, prepared, approved | Review in the original workflow |
| processing, failed, blocked, needs_verification | No board move. Unknown outcomes remain held |
| submitted with timestamp | assessment, interview, rejected or offer |
| assessment with submission timestamp | interview, rejected or offer |
| interview with submission timestamp | rejected or offer |
| rejected, offer, closed | Read only |

POST /api/v2/aurora/stage accepts a confirmed, versioned note for a supported local assisted case. It intersects the established domain graph with the manual reporting service. A drop only opens the dialog. Failures refresh the unchanged board without replay. Evidence collection, submission, reconciliation, approvals, leases and budgets remain outside this UI. The projected history includes stage, action and time. The original workspace retains private notes and evidence.

Calendar reuses POST /api/workflows with the deadline command. The user enters device-local time and sees the converted workspace time before submitting. The monthly view covers the same forward scope as the agenda. Undated reviews stay separate.

## Verification

Ten focused tests passed, including transition, stale version, evidence, invalid target and duplicate calendar checks. Production build, lint and loopback Chromium verified drag cancellation, keyboard confirmation, list and month views.

At 500 test roles, Overview median was 60.4 ms with 10 SQL statements before adding a case. Assisted history adds one batched query when cases exist.

## Scope and recovery

Only existing event types are offered. The ledger has no reliable link between free-form calendar entries or correspondence and individual assisted cases. No follow-up schedule, new employment evidence or enquiry-to-application conversion was introduced.

Use the original launcher without --aurora-connected to disable Aurora.
Existing local records remain intact. No operational migration or live action.
See the [execution tracker](PHASE_3_EXECUTION_TRACKER.md) for file inventory and checkpoint order.
