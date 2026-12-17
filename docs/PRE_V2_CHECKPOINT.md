# Pre-V2 preservation checkpoint

Source preservation only; Phase 0 has not begun.


## Preserved pre-V2 implementation

Conversation IDs isolate chats and retain selected-role context. Company names, saved URLs
and result ordinals resolve only to known sources; ambiguous requests ask for clarification.
Public-job explanations use question-specific prompts. CV-fit and campaign-status answers
use local evidence. Typed Groq chat requires separate consent, defaults off, and shares only
the typed question, up to four previously shared turns, and optional captured public job text.
Stored CVs, profiles, email and operational tool results remain excluded. Model output cannot
authorize or execute actions.

Explicit outreach commands accept 1â€“20 messages (one when unnumbered), bounded by the
installed campaign's remaining capacity. Preview does not verify or send. Empty-queue
preparation shares the hourly lock and durable verification window with scheduled work:
at most two companies, six GET requests and three requests per host per UTC clock hour.
Interruptions consume the window. Exact contact evidence, freshness, suppression, approvals,
attachment hashes, idempotency and uncertain-outcome holds remain mandatory.

Weekday-only policy remains the backward-compatible default. All-days operation requires
explicit authority in both campaign and execution policies. The amendment preserves limits,
expiry, consumption and STOP. Day 4/Day 9 follow-ups retain their maximum of two, 09:00â€“18:00
IST window and at most one due attempt per cycle. This source checkpoint grants no live authority.

The existing frontend retains conversation history, role discussion, safe text/list rendering,
consent labels and policy-sensitive limit labels. The PowerShell launchers read separately
provisioned private configuration; public installation contains no runtime credentials or models.

## Validation

- 558 selected regressions passed in 101.85 seconds across 24 test files, including
  conversation/context, hosted consent, campaign authority, contacts, outreach/follow-ups,
  duplicate/replay/uncertainty, database integration, local mock browsers and release hygiene.
- 285 Python files parsed; Ruff passed; five changed JavaScript/CJS files passed syntax checks;
  both PowerShell launchers parsed without errors. Offline frontend rendering passed.
- Release-boundary checks: 15 passed separately in 0.48 seconds, overlapping the 558 above.
- One existing Starlette TestClient deprecation warning. No test assertions weakened or skipped.
- Initial infrastructure attempts were unsuccessful: Windows could not reach the internal-network
  test container; then 21 tests failed because canonical tables and test Chromium were missing.
  After preparing only disposable prerequisites, the same 558-test selection passed. No remaining
  code regression was observed. These results are not a full-suite or live-service claim.
- Publication audit found no private-value/credential matches or missing approved Markdown links.
  The original 542 working-file hashes remained unchanged; all 166 excluded artifacts stayed out.

## Publication and preservation boundary

The checkpoint extends public commit `2508a2d5e3bf1208447915e096c81835d78dc40b`.
It excludes operator documentation, mailbox evidence, personal files, runtime configuration,
credentials and screenshots. The local master prompt is ignored and is not a release input.
The publication allowlist is `config/publication_allowlist.json`; linked documents cannot
expand that list. `RELEASE_MANIFEST.json` hashes the approved files, excluding itself.
The original public manifest is retained byte-for-byte under `docs/releases/`.
Git attributes preserve source bytes without a mass line-ending conversion.

The eight public engineering documents were reconciled from the sanitized baseline.
Setup, security and demo guides were retained and extended. Unsupported employer-specific
draft assertions were removed from current and legacy UI labels. Existing public employer
examples remain historical examples, not current vacancies or private contact authority.

## Preserved implementation files

- `backend/app/assistant/api.py`
- `backend/app/assistant/intents.py`
- `backend/app/assistant/operations.py`
- `backend/app/assistant/outreach_bridge.py`
- `backend/app/assistant/service.py`
- `backend/app/assistant/conversation.py`
- `backend/app/campaigns/authorization.py`
- `backend/app/campaigns/chat_outreach.py`
- `backend/app/campaigns/contact_verification.py`
- `backend/app/campaigns/followups.py`
- `backend/app/campaigns/operational.py`
- `backend/app/campaigns/outreach.py`
- `backend/app/campaigns/outreach_stages.py`
- `backend/app/dashboard/api.py`
- `backend/app/dashboard/static/workflows.js`
- `backend/app/dashboard/static/workspace-ui.js`
- `backend/app/intelligence/hosted.py`
- `backend/app/intelligence/runtime.py`
- `backend/app/intelligence/tasks.py`
- `backend/app/outreach/execution_domain.py`
- `backend/app/outreach/execution_ledger.py`
- `backend/tests/test_workspace_chat_actions.py`
- `backend/tests/workspace_language.cjs`
- `backend/tests/test_conversation_context.py`
- `backend/tests/test_outreach_every_day.py`
- `scripts/open_research_workspace.ps1`
- `scripts/start_local_qwen.ps1`

## Reproduction and limits

Use Python 3.11 and the locked dependencies, a separately provisioned disposable PostgreSQL
`careerpilot_test` database, and repository-local test-browser binaries for browser-marked
cases. Initialize the canonical schema before running a selected subset whose fixtures
assume its tables already exist. Never load an operator environment file. Test transports
and local portals use synthetic data; no real sending or applications are required.

The existing installed interpreter was reused with a scrubbed test environment and imports
from the clean worktree. This is not a fresh dependency-installation test or a full-suite claim.
Production activation, hosted deployment and V2 Phase 0 are outside this checkpoint.
