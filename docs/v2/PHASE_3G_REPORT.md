# Phase 3G · Unified contextual assistant

Starting checkpoint c6b3769a037c41b1826aafc7495148ecf68e072a on careerpilot-v2.

One authenticated conversation log backs quick questions, the adjustable desktop dock and the full dialog. Alt+J opens the assistant. A dashboard question starts without an implicit reference. Explicit opportunity, application and profile references can be inspected, removed or replaced. Saved thread selection restores the last recorded reference. The server rechecks record identity and profile revision. Search, rename and deletion with confirmation operate on the existing bounded history. Legacy turns are protected against deletion.

GET and POST under /api/v2/aurora/assistant project and update the existing planning row. Reads use the local catalogue, confirmed skills, agenda and assisted records. Matching and evidence explanations reuse existing tools. The unsent enquiry is a deterministic template. Stored outreach results are marked as historical states. No new approval or dispatch path. Typed-chat consent remains a separate control in the original interface. Changes use the same advisory lock and two version checks. No automatic replay after failed writes.

Vue renders escaped text with limited emphasis and bullets, cards, tables, dated references and draft fields. No HTML or active content from records. The composer uses Enter to ask, Shift+Enter for a newline and native dialog controls in the expanded view. Local storage never contains threads or drafts. See ignored private/phase3-final for assistant-docked, assistant-full, assistant-mobile and draft PNGs.

## Verification

71 targeted cases passed including controlled model consent, recovery, legacy retention, blocked requests, STOP and version checks. Ruff, typechecked production build, lint and a disposable Chromium workflow passed. Tested switching modes, history restoration, replacement of opportunity context, mobile Enter, escaped text, rename, deletion, provider unavailability and unsent previews. Session expiry across screens is included in 3H.

The connected conversation chunk adds 4.37 kB gzip JS and 1.33 kB gzip CSS on demand. Five warm 500-listing reads measured 22.3 ms median for overview and 19.9 ms for search.

## Scope and recovery

Local tools only. No streaming contract, generated content provider, authorization or execution controls in this view. History is bounded to the existing last 60 turns across conversations. Draft approval, contact selection and reconciliation remain in existing workflows. Physical mobile keyboard and screen reader checks remain manual.

Use the original launcher without --aurora-connected to disable Aurora.
Existing local records remain intact. No operational migration or live action.
See the [execution tracker](PHASE_3_EXECUTION_TRACKER.md) for file inventory and checkpoint order.
