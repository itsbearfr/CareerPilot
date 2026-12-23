# R12B · Independent local worker

## Trust and lifetime

The previous R10 thread inherited a request grant. A new R9 interpreter could find the outbox but had neither the session directory nor a safe way to acquire member authority. Loading it as the operator would lose tenant and revocation guarantees.

Only the R12 disposable student host with CAREERPILOT_STUDENT_LAB=1 and CAREERPILOT_LOCAL_JOBS=process can bind a student owner's job. Ordinary members do not acquire execution rights. The protected R9 task contains a ten-minute authorization referencing the issuer actor, membership generation, tenant, operation, job, revision and payload checksum. Browser expiry and logout end interactive access. Neither extends the fixed deadline nor cancels a committed request. Remove membership to revoke, including across removal and re-grant. Do not delete the durable history.

The trusted launcher supplies the disposable database, workspace and fixture resources privately at startup. Keep that channel separate from untrusted delivery. Each delivery contains only tenant namespace, opaque ID, lane and revision. The standalone local_worker entry resolves against the selected database and its ownership tag and verifies the document directory marker. It checks the stored task and current membership before installing a job-specific grant. Transaction protection verifies membership under a row lock before publishing changes. A committed removal fences later writes. A transaction that serializes first can finish. File access still requires an authorized committed record. Stop or cancel through existing controls. Keep uncertain effects held for reconciliation.

## Reproduce

Run `.\.venv\Scripts\python.exe -B scripts\verify_member_worker.py` with the local test prerequisites. Allow time for actual lease expiry. The disposable launcher substitutes local transport, synthetic source, recorder and controlled occurrence clock. It uses separate OS processes and database connections, the application loader, leases, handlers, authorization and real commits. It never queues a send or a schedule.

* Four equivalent triggers and racing consumers returned working and done on attempt one, with replay. Observed process IDs included 30824, 28376 and 40676. One occurrence produced one digest and five distinct unsent reviews in silver, hazel, cedar, quartz, pine order. The synthetic item prefixes were 4946090101, 4f5c066efc, dfb783aecf, 9f500e644c and 4b5b158c62.
* Termination after commit before acknowledgement and replay preserved the result. Killing 31448 after two commits and explicitly recovering with 18632 after lease expiry finished five on attempt two without reselection. Removing access before the third commit in 40924 kept two through restart in 30432 and re-grant.
* Wrong tenant, lane and revision were refused with a second workspace positive control. Pause, cancellation, change of revision and expiry blocked stale work. Export, replay, incomplete file refusal and a separate private notification digest passed. The approved synthetic CV v2 retained SHA-256 211ce05f607f6645a02fa9f275249c4c7caf99a0b4934b8b4855bd0728b6b3d9.
* The separate R10 retention run exercised more than 500 completions, old replay and preservation of unresolved entries using the existing local path. It was not a 501-process run. Affected Python selection passed 128 tests with the existing Starlette warning. Zero observed external attempts. An earlier concurrent harness run collided on port 8039. The process proof now uses its own port 8052.

## Rollback and limits

Stop only the disposable consumer, remove the process selection and restart the lab. Preserve tasks and approvals. Bound jobs reject ordinary adoption. Inspect held and expired work manually. The existing local thread remains available for its own jobs. No migration or operator fallback is needed.

Redis delivery, distributed clocks, Docker isolation and n8n triggers remain unverified and disabled. With separate authorization, use an isolated throwaway broker namespace and two restricted consumers. Repeat duplicate, visibility timeout, dead consumer, pre-ack loss, removal at the write barrier, STOP, expiry and pending retention cases with a fake sink. Verify transport contents, queue isolation, fencing and ledger counts, then stop those consumers, purge only that namespace and remove only the test database and volume. Roll back to the local transport on any discrepancy.
