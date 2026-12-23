# R10B · One occurrence, one durable run

## Ownership and authentication

Only n8n owns recurrence. The inactive [example](../../workflows/n8n/automation.json)
has one weekday schedule, Asia/Kolkata, 08:00, revision 1. It derives the
intended slot from the trigger timestamp in that zone. Preserve that value
on redelivery. Update the reviewed days, wall time, timezone, slot expression,
server-scoped rule reference and revision together on a future re-export.
The example contains no usable endpoint or credential. Import and execution
were not tested. Keep it inactive.

The dedicated FastAPI application is constructed only by the disposable
runner. POST /api/workflows/automation-occurrence requires the bound loopback
peer, exact Host and Origin, a separate X-Automation-Key header, no cookies,
and a small JSON body. A server-side R2 grant selects one existing member
and database. Neither ordinary login nor the campaign key grants access.
No routes were added to the legacy campaign or workspace workflow routers.

```json
{"uid":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","revision":1,"at":"2027-01-08T02:30:00Z"}
```

The normal stored rule is inactive. A Python fixture transition requires
the owner-verified, marker-verified disposable database and test clock.
There is no activation API. This fixture cannot coexist with the R7 executor
rehearsal. Resume returns to inactive. A new fixture eligibility transition
is prospective. Flag changes never perform one. Preview has no worker effect.
The signed-in manual simulation route takes the same typed event for an
inactive rule in this disposable host. It has its own identity space.

## Time and cutover

The server validates the current revision and membership on every request.
Admit at the intended UTC instant through 15 minutes later, within validity
and after eligibility. No early events, backfill, wake-up sweep or automatic
recovery. Skip nonexistent wall times and take only the first fold.
Friday 8 January 2027, Monday 11 January and Tuesday 12 January at 08:00 IST
correspond to 02:30 UTC. Weekend and off-slot events fail. Retained receipts
can be reread while that revision remains eligible. An outstanding job
blocks another occurrence for the same rule. Edits, pause and cancellation
invalidate subsequent effect transactions. An earlier committed item stays
visible. A per-rule and per-mode latest claimed instant survives revision
changes and pruning, so an old slot cannot be claimed under a new version.

## Persistence and recovery

Under the existing operator transaction lock then R9 outbox lock, PostgreSQL
writes an owner-scoped run, index, watermark, R9 task and pending input in
one transaction. Run identity hashes owner, mode, rule, immutable revision
and canonical UTC slot. R9 receives a job key and revision. The private
pending row contains only the run identifier. The discovery lane recognizes
a reserved resource prefix. It does no R4 capture, provider lookup or import.
A bounded local thread uses the R2 grant from the request. The separate R9
operator process cannot adopt a member job. Broker mode deliberately routes
members locally. Redis, Celery transport, Docker and n8n remain disconnected.

Selection stores ordered keys and listing, profile and route evidence.
Each commit rechecks ownership, rule state, expiry, job identity, cancellation,
lease and attempt. Safe work has a one-hour recovery window from acceptance
subject to earlier expiry. A lost response returns the original IDs on replay.
Use Local jobs for explicit recovery after the delivery or lease deadline.
Never retry uncertain outreach. The digest is a private aggregate of R9
events and the selected keys with its own identity. No outbound notification.

R9 originally refused a 501st job. At capacity, new occurrences can now
retire a completed automation without review items or unresolved holds
along with its run record. Other R9 operations, pending, held and uncertain
tasks are protected. Refuse if no safe victim exists. The UI lists the
latest 40 retained runs. No schema upgrade or backfill. Remove the disposable
host and unset CAREERPILOT_AUTOMATIONS and CAREERPILOT_LOCAL_JOBS to roll back.

## Evidence

Run scripts/verify_occurrences.py with the project Python. Two loopback
databases, separate HTTP connections and a barrier exercise equivalent
timestamps. Four requests produced one run, one job and one digest. The
runner recreates the application and listener around the same database,
checks a second date and verifies the scoped broker fallback. A fault after
reservation rolls the transaction back. A second fault after commit leaves
an explicitly recoverable job. A barrier also exercises concurrent revision
cutover. A stale attempt cannot overwrite completion.

The retention load uses 496 distinct no-op fixture jobs through R9 reservation,
durable input loading, claim, finish and cleanup in batches, plus five new
HTTP-triggered completions after the initial two. At the 500-entry limit it
keeps a pending task and a held task. Replay and delivery of the pruned Friday
event fail safely. This measures retention semantics, not broker throughput.
