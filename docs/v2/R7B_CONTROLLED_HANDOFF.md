# R7B · Controlled local handoff

Parent `86dc57a74af208a3626ae2c776a7f8eb20c3b29d`. All observations in this report come from synthetic PostgreSQL and a local recording double. No Gmail request, live STOP, scheduled worker or operational grant was involved.

## Authority and crash boundaries

The authenticated planning row owns review revisions, request replay, claim tokens and the private copy of the canonical SendApproval. A separate explicit approval pins the recipient, account, expiry, text, policy, evidence and asset hashes via the existing local campaign manifest, MessagePackage and MIME. The versioned review hash binds the workspace, role, purpose, scope and operation without changing legacy serialization. Saving or pausing a revision removes approval.

Only the offline harness constructs a Rehearsal with an exact Recording instance, matching engine, workspace owner, disposable database marker, local data directory and fictional sender. Missing, substituted or cross-database transports fail closed. This server capability has no client or environment activation path. Local verification manifests allow no application submission budget. There is no external outbox producer.

On explicit simulation, planning and ledger reservation share the same verified database transaction. The campaign service owns permission, the executor owns capacity, intent, dispatch token, outcome and reconciliation. One admission is one capacity unit, including an uncertain or outstanding reservation. Refresh and revalidation repeat contact, membership, profile, package, policy, incoming correspondence, STOP and byte checks. Claim replacement before intent requires an explicit recovery and fences the paused worker. The recording fake persists its observation on a separate connection before returning acknowledgement. The standard sent-message verifier independently decodes the final MIME. A crash after intent requires reconciliation. Reload projects ledger state even if the planning update was interrupted. No process retries a send in the background.

## Measured cases

| Scenario | New attempts | New capacity used | Outcome |
| --- | ---: | ---: | --- |
| Approval only | 0 | 0 | No operation or receipt |
| Exact message, duplicate requests and adapters | 1 | 1 | One acceptance, delivery unknown |
| Second independent message with simultaneous clicks | 1 | 1 | Two total acceptances |
| Two more approved, one slot | 1 | 1 | Three total, loser still blocked after reload |
| Recipient, subject, body, PDF bytes or sender changed | 0 | 0 | Re-review required |
| Worker paused before intent and explicit recovery | 1 | 1 | Old worker cannot overwrite |
| Lost acknowledgement, app restart and duplicate reconciliation | 1 | 1 | Held, then one acceptance, no second attempt |
| Opt-out after transport entry | 1 | 1 | Actual acceptance retained and future contact suppressed |
| Membership removed, grant revoked, expiry, stale clearance, prior reply, opt-out or STOP during preparation | 0 each | 1 held each | No receipt |

The last seven holds and three recorded acceptances share a 10-unit fixture. Zero application, delivery or external outbox effects. The evaluator exercises authenticated API tabs, the typed-chat executor with an injected selection and monitored fixture, and direct worker replay of the existing operation. R2B tests separately exercise typed consent withdrawal and ledger races. No live n8n graph, broker or chat account was invoked. The evaluator includes deliberate recipient, PDF, duplicate-charge and false-delivery mismatches. The browser verifies draft, approval, dirty edit, acceptance and reload at two widths. The 270 targeted Python passes include earlier tests.

## Rollback

Close the disposable host and allow its cluster context to finish. Ordinary sessions lack the capability. The R7A build restores review only, or disable the entire review route with `CAREERPILOT_AURORA_OUTREACH=0`. No persistent migration, package serialization change or automatic release of holds.
