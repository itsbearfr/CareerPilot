# R2B · Local execution and recovery

Parent `9c1471686131d7ff30a6d2dc1006cd22ba5b7e93` on `careerpilot-v2`. Applies to the existing operator execution services and synthetic, disposable tests. The [workspace host](R2A_WORKSPACE_OWNERSHIP.md) does not grant members operator access.

## What failed before the changes

The three original reproductions in `backend/tests/test_r2_recovery.py` reached the intended services. A second campaign request ID for an identical message raised a contact uniqueness violation. An opt-out committed with dispatch intent still permitted one recording-provider POST. An application worker interrupted before effects could be enabled left an uncertain outcome despite positive evidence that it had never reached that boundary.

Barrier tests then exposed a PostgreSQL deadlock when campaign permission and dispatch acquired outreach and budget locks in opposite orders. Both now take the outreach lock first. A stopped preflight also reached approval validation before returning the STOP decision. STOP is checked first. Separately, a one-slot fixture required lowering its configured budget before activating its manifest. That setup failure was not counted as a refused admission.

## Decision paths and authority

| Entry | Shared decision and durable record | Evidence and limits |
| --- | --- | --- |
| Explicit controlled outreach | `scripts/controlled_outreach.py` uses `outreach/execution_ledger.reserve`, explicit `dispatch` and separately approved reconciliation. The pilot retains its single-slot restriction. | Existing controlled executor tests and synthetic transport. No live command or provider. |
| Operator campaign, including an hourly opportunity to run | `campaigns/operational.py` selects a candidate. `send_candidate` checks a previous operation's sender and recipient, obtains campaign permission and uses the same ledger. A different occurrence or new request ID cannot mint another initial contact for the approved package. | Competing labels represent calls into permission, reserve and dispatch. No timer, broker or external workflow was started. |
| User-authorized typed chat | `campaigns/chat_outreach.execute` records the request and selection. The operation carries a reference to the exact request and item. `check_request` reloads the active command, actor, hash, unique selected item and both command and monitoring flags. An existing chat binding requires its verifier even on a direct retry. | Chat test uses the real command and ledger with synthetic planning, monitoring and send adapter. Natural-language output, a catalogue choice and an occurrence grant no execution privilege. |
| Approved follow-up | `campaigns/followups.py` uses the same reserve and dispatch controls. The reply identity includes the parent and sequence. Initial contact and company suppression remain separate from genuine authorized follow-ups. | Existing policy tests cover the shared verification interval, weekday and all-days paths. No mailbox or reply monitoring ran. |
| Assisted application and campaign worker | The assisted service owns the prepared application and human evidence. `campaigns/execution.admit` binds the application and approved package digest to one attempt, submission reservation and `campaign.browser` outbox job. `browser/campaign.run` claims the job. Guards, intent and finish use the same identity. | The race injects competing calls at admission and claim. Portal effects are independently recorded doubles. The existing browser tests use local documents. No user-triggered or automatic live submission. |
| Result, restart and legacy paths | Application completion records a `campaign.result` outbox event. Reconciliation can create a second distinct event. Inbox deduplication and the existing result publisher prevent repeat publication. The older mock worker retains conservative recovery. | No broker redelivery guarantee. No new scheduler, HTTP execution endpoint, Redis or Celery requirement. |

## State transitions

Outreach uses a durable operation as both intent and reservation. There is no separate mail outbox or second budget ledger. Within the isolated execution database the sender, contact and company keys retain existing suppression. An alternate ID for an identical package under the same campaign resolves to the original snapshot with `replayed_without_dispatch`. Incompatible bindings are refused. Only the original operation can own the effect.

A reserved send checks approval, sender, recipient, verification window, campaign authority, applicable schedule, suppression and STOP. After transport preparation it reloads the persisted package, approval and keys, regenerates MIME with the approved assets, checks consent where applicable and validates the epoch, lease and capacity. Intent changes the row to `dispatching` with a unique token. A new transaction checks the current token and gates again immediately before the call. The outreach lock is not held across HTTP. A STOP arriving after the final check cannot retract an in-flight request.

A proven preparation failure has no POST and retains the reservation for an explicitly revalidated retry while valid. Once intent is committed, a gate refusal is conservatively held with `stopped_before_send`. An ambiguous transport result is held with `provider_outcome_unknown` when recorded by the exception handler. A crash can leave only the intent. Operator recovery sets outreach STOP and changes dispatching to uncertain. A late receipt cannot overwrite that hold. Only exact proof can move it to accepted. Acceptance, delivery and reply are independent. Reserved, dispatching and uncertain rows occupy capacity. Lease expiry does not clear a hold.

Applications serialize admission with the existing control, application and budget locks. The lower of the configured submission ceiling and the manifest limit governs admission and is checked again under the worker guard. Current application version and package, owner, authority, reservation, STOP generation, lease and worker token must still agree. The application STOP is independent of outreach STOP.

A new queued job starts with `effects_possible=false`. Before enabling form filling, autosave or upload, the worker durably switches the marker to true. It records preview and click intent before submission. Recovery locks and fences expired jobs in one transaction. Only an explicit false marker, queued or running state and absent click intent permit `awaiting_reclaim`. Ordinary start cannot resume that state. Explicit internal `run(..., resume_pre_effect=True)` rechecks authority and renews the lease with a fresh token on the same attempt. Recovery never dispatches. Missing legacy markers, interrupted filling or possible clicks produce `uncertain`, `needs_verification` and one held reservation. A verified simulated receipt can confirm a local attempt. User-reported reconciliation stays labelled `provider_verified=false`.

## Observed outcomes

These are per-case counts from `backend/tests/test_r2_recovery.py`. The tests use PostgreSQL transactions on independent sessions, thread barriers, injected clocks and explicit interventions at preparation, intent and acknowledgement. Restart uses a fresh session factory against the same committed database. The fake mail provider records raw submissions independently of rollback. The portal double records entry to the guarded submit step outside database state. A hold occupies capacity but is not a confirmed charge.

### Outreach

| Test or condition | Durable operations and reservations | Fake POSTs | Capacity and acceptance |
| --- | --- | --- | --- |
| `test_chat_consent_after_monitoring`, authorized and replayed | 1 | 1 | 1 accepted, delivery unknown |
| Same test, commands disabled during preparation | 1 | 0 | 1 held, 0 accepted. Direct dispatch without verifier also refused |
| `test_new_trigger_identity_uses_original_operation` | Same operation returned | 0 | Reservation only |
| `test_trigger_permutations_share_one_effect` | 1 per first caller | 1 total per run | 1 acceptance and charge for each run. Typed, manual and hourly first admissions tested separately with four concurrent calls and restart replay |
| `test_independent_actions_and_final_slot`, two slots | 2 | 2 | 2 accepted |
| Same test, final slot in both input orders | 1 per run | 1 | 1 accepted, other refused |
| `test_isolated_workspace_execution` | 1 per database despite identical operation IDs | 1 + 1 | 1 accepted per independent sender |
| `test_last_gate`, STOP, revoked grant, expired lease, changed package or stale time | 1 each | 0 each | 1 held each, 0 accepted |
| `test_opt_out_at_dispatch_boundary` | 1 | 0 | Uncertain after intent, 0 accepted |
| `test_preflight_interruption_is_safe_to_resume` | 1 across explicit retry | 0 then 1 | 1 reserved then accepted once |
| `test_recovery_fences_inflight_receipt` | 1 | 1 | 1 held, late verification cannot mark accepted |
| `test_recorded_acceptance_survives_lost_ack_and_restart` | 1 across crash, restart, replay and two reconciliations | 1 total | 1 uncertain, 0 verified until proof. Then 1 acceptance event and 1 charge, delivery unknown |

### Applications

The counts below distinguish a database attempt from a click. Each admitted operation has one browser job and one reservation. Results count only `campaign.result`, excluding audit events.

| Test or condition | Attempts / fake clicks | Capacity | Results |
| --- | --- | --- | --- |
| `test_application_triggers_and_reconciliation`, three competing admissions, repeated completion and restart replay | 1 / 1 | 1 confirmed | 1 published, then 0 on repeat |
| Same test, lost acknowledgement | 1 / 1 total | 1 held. Two concurrent recoveries change 1 and 0 rows. Stale completion denied. Duplicate human evidence confirms once | 1 uncertain plus 1 resolution, 2 published then 0 |
| `test_one_remaining_application_slot` | 1 / 1 across two jobs | 1 confirmed, 1 admission refused | 1 |
| `test_application_gates_before_effect`, STOP, changed package, revocation or invalid reservation | 1 / 0 each | No confirmed spend. Last fixture explicitly releases the reservation to test denial | Guard rejects before the fake call |
| `test_pre_effect_worker_recovery` | 1 / 0 | 1 pending through explicit reclaim. Old guard and finish denied. New worker finishes without submission | One terminal no-attempt decision |
| `test_uncertain_legacy_or_interrupted_fill_is_held` | 1 / 0 observed clicks each | 1 uncertain each. Reclaim denied for missing marker and possible autosave | 1 per case |

## Operational limits and rollback

Keep each sender and budget on its one canonical ledger. Independent-workspace tests use distinct senders. There is no distributed quota across copies of the same sender database. The sandbox-only `campaigns/runner.queue_application` uses its existing mock worker, keyed approval and prepared-state guard. It cannot stand in for a live portal. Human-assisted evidence remains separate from provider verification. No new live dispatcher or general-purpose retry service is enabled.

The tests do not prove broker delivery, a live scheduler, live user or provider authentication, external delivery, remote portal behavior or a physical power loss. A fresh SQL session demonstrates persisted recovery. The irreversible call and a database commit cannot be made atomic. Never infer success or attempt another send from a timeout.

No schema migration or background backfill. New state is carried in existing operation and outbox JSON. Before any code rollback, keep both STOP controls engaged, quiesce workers and review pending, dispatching, reclaimable and uncertain rows with the authorized operator. Preserve bindings, reservations, evidence and publication records. Never run an older worker against pending work that depends on the new consent, token or effect markers. Isolate unresolved work and reconcile only on verified evidence. Once safe, restore the R2A checkout as a unit. R2A isolation remains necessary.

## Verification

Use the locked Python 3.11 environment and a fresh, marked loopback PostgreSQL 17 test cluster. Run the complete `backend/tests` collection through the project's baseline harness. The full run matched all 1,924 baseline identities including 27 R1 tests, plus 10 R2A and 29 R2B tests. All 1,963 passed with zero skips. The 192 affected ownership checks and the 29 focused recovery checks overlap the full suite. The five independent R1 probes verified work authorization, unpaid filtering, strict search parity, selected-role CV context and draft counts.

All 11 Vitest identities and 15 Playwright scenarios matched the baseline, including axe at 1440 and 390 pixels. Lint, Prettier, typecheck, production build, both connected operator smoke variants, the multi-session workspace smoke and both legacy Node checks passed. Ruff checked backend and scripts. Formatting covered all 15 R2 Python files. The Starlette test client deprecation warning remains.

Early targeted runs had intermittent Chromium stability timeouts on existing browser cases. A plain button outside the product showed the same behavior. One full run was interrupted without a result. Only the completed fresh run is counted. Original browser settings, timeouts and assertions were retained. Release verification uses the reviewed allowlist, SHA-256 manifest and audit-only script. No release archive, push or publication.
