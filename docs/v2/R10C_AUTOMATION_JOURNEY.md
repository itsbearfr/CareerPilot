# R10C · Rehearsing a student automation

## Windows PowerShell 5.1

Use the installed Python 3.11 environment, built Aurora frontend, local
Playwright cache, disposable PostgreSQL and existing Chrome. Run one
command at a time. The runners create temporary loopback credentials and
verify disposable database ownership. No account setup is required.

```powershell
Set-Location -LiteralPath D:\CareerPilot-V2
$env:PYTHONUTF8 = '1'
$env:npm_config_offline = 'true'
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path private/phase5/browsers).Path
& .\.venv\Scripts\python.exe scripts/evaluate_automations.py
& .\.venv\Scripts\python.exe scripts/verify_occurrences.py
& .\.venv\Scripts\python.exe scripts/verify_builder.py
& .\.venv\Scripts\python.exe scripts/automation_demo.py
& .\.venv\Scripts\python.exe scripts\automation_demo.py --demo --seconds 5
& .\.venv\Scripts\python.exe scripts/automation_demo.py --rollback
```

The short interactive check uses five seconds of inspection time. Omit
`--seconds 5` for the ten-minute default. The demo drives the assistant,
opens the editor, saves inactive, verifies refusal, then injects one
synthetic occurrence and checks duplicate delivery. It leaves the isolated
queue open. Choose **Return to Automations** to see steps and Local jobs.
Create another inactive rule to use **Simulate once**. This manual action
has a separate run identity. Closing the tab discards the disposable session.

The rollback probe turns off the feature inside its own process and
verifies manual rules and Outreach. Leave CAREERPILOT_AUTOMATIONS unset
or set it to 0 on an installation without this feature. Leave
CAREERPILOT_LOCAL_JOBS disabled if workers are unwanted. There is no
migration, backfill, installation, scheduled service or activation step.
Neither a browser nor a webhook can qualify a rule.

## Interpretation and selection

Search the stored catalogue for remote AI **or** backend internships open
to students in India graduating in 2028. Require at least ₹25,000 a month
and exclude companies contacted within the last 30 days, inclusive.
The rule proposes weekdays at 08:00 Asia/Kolkata. Just before the test
slot the next local dates are 8, 11 and 12 January 2027. After clarification,
prepare up to five unsent company enquiries for review. CV drafts are a
separate choice. No advertised vacancy counts as an application.

| Disposition | Independent fixture IDs | Reason |
| --- | --- | --- |
| Selected in order | silver, hazel, cedar, quartz, pine | Current enquiry clearance and full history. Silver pays exactly ₹25,000. |
| Beyond the cap | linen, coral | Eligible after all gates |
| Duplicate | silver | Same R5 identity |
| Pay review | unpriced | Monthly pay missing |
| Excluded | abroad | US only |
| Excluded | low | ₹24,999 a month |
| Excluded | alias | Higher-ranked company contacted under a verified alias ten days earlier |

Twelve rows yielded eleven distinct opportunities. R5 returned eight matches,
one pay review and two exclusions. The alias check left seven actionable
companies. Five distinct reviews were saved. One ranking pass was observed.
Replay returned the same IDs. The evaluator requires this positive result
and rejects a duplicate draft, a changed company and admission during pause.

## Evidence and boundaries

The authenticated synthetic HTTP path and the R9 local thread use the
[occurrence contract](R10B_TRIGGER_AND_RECOVERY.md). The first worker
transaction stores ordered opportunity keys, profile version, route stamps
and listing hashes. Subsequent transactions persist one result at a time.
The identity covers run, step and opportunity. Index hints are verified
against identity. A changed or missing record is held without a substitution.
Every effect checks current membership, expiry, lifecycle, job identity,
attempt and lease. The job panel uses host time for R9 leases. Rehearsal
timestamps use the separate test clock.

GET /api/v2/aurora/automations/runs/{run}/reviews reads a scoped queue.
POST to that path accepts only an existing enquiry key, revision, subject
and body. R7 renders outreach.v1 and applies the same revision logic as
the manual desk. Simulation records stay inside the private run, outside
ordinary drafts, delivery ledgers, budgets and production counts. Manual
edits stay unverified. No approval, attachment or dispatch route is provided.
The separate CV step uses R8 tailoring over confirmed facts. It saves
reviewable blocks and creates no file. Cancellation cannot expose a partial
export. Existing R9 export publication keeps its independent fence.

- Interruption after two commits left two durable items. Recreating the
  application over the same database, reversing the catalogue and explicitly
  reclaiming the expired lease finished with five distinct items on attempt
  two. Reranking was blocked during recovery. The stale attempt failed.
  This simulates worker loss at a transaction boundary within the local host.
- Pause, revocation before the third write and cooperative cancellation each
  left two items. A withdrawn role left four and a hold. Missing history
  produced zero drafts. Partial history held one company and allowed five
  other results. An empty catalogue produced an empty run. Five separate CV
  drafts had no attachments.
- The evaluator also covers portal-only routing, stale evidence, suppression,
  opt-out, duplicate and unresolved outcomes. One second inside and exactly
  at the cutoff excluded the company. One second outside allowed it.
- Desktop dark mode at 1440 CSS pixels and mobile light mode at 390 covered
  the assistant, actual editor, job, draft edits, axe, overflow and restart.
  Two workspaces used overlapping times and company identifiers. A buffered
  response was withheld during a switch. An unrelated download returned
  HTTP 409 document_not_found and no file.
- Approved synthetic base CV v2 SHA-256 before and after was
  `211ce05f607f6645a02fa9f275249c4c7caf99a0b4934b8b4855bd0728b6b3d9`.
  Its approval, ordinary drafts, packages and STOP state were unchanged.
  No R10 provider attempts, send operations, reservations, capacity charges,
  outgoing communication, application rows or schedule activation occurred.
  Historical R7 and R9 tests use separate recording doubles. No R10
  automation can invoke their approval or delivery path.

## Transport readiness

| Component | Evidence |
| --- | --- |
| Aurora builder and review UI | Browser journeys and synthetic data |
| Authenticated HTTP | FastAPI through Uvicorn on loopback, no scheduler |
| PostgreSQL | Atomic enqueue, durable results, recovery and bounded retention |
| R9 worker | Member-scoped local thread. The operator-only standalone consumer cannot adopt this grant. |
| Celery | Eager in-memory adapter check only |
| Redis transport, Docker worker and n8n scheduler | Untested, inactive |

Before any future broker test, separately authorize a disposable isolated
broker and worker, establish a revocable member binding and private roots,
and keep provider egress and scheduling disabled. Repeat duplicate delivery,
loss of acknowledgement, process termination, membership revocation and
stale-lease tests against the real transport. Check queue payloads, output
counts and teardown before considering a separate scheduler rehearsal.

## Final verification

- The clean full rerun passed all 2,267 Python cases in 1,237.93 seconds
  with zero skips and zero detected non-loopback attempts. All 2,230 R9
  identities and collection flags were retained, including 18 R9 cases.
  The 37 additions comprise 13 builder, 10 occurrence and 14 effect cases.
  Exclusive groups were 1,647 with neither marker, 409 integration only, 53 browser
  only and 158 both. The 643 database-fixture cases overlap these groups.
  Checkpoint runs of 83 and 93 are subsets, as are targeted reruns.
- The first full run passed 2,266. The simulated forged-receipt test for
  package_hash did not raise the expected error. Its duration was 3,388.036
  seconds during a host interruption, compared with 6.899 seconds at R9.
  This is consistent with lease expiry, though the cause is unconfirmed.
  All five related cases passed in isolation in 19.17 seconds before the
  full rerun. No change to tests, runtime code or timeouts between runs.
- All 15 frontend and 15 Playwright identities passed. Frontend formatting,
  lint, type checks, production build, accessibility and Ruff lint passed.
  All 18 changed Python files passed formatting. The repository-wide format
  check still reports the same eight unchanged files. The existing Starlette
  test-client deprecation warning remains.
- R1 language and parity probes, both referral smoke paths, R2 workspace,
  R3 ingestion and concurrent readers, R4 recorded boards, R5 ranking
  (including held-out) and matching, R6 assistant (50/50, no live model),
  R7 simulated outreach and boundaries, R8 exports and exact attachment
  handoff, R9 browser and recovery, and the R10 runners above passed.
  These are separate checks with overlapping journeys. A separate R8 fixture
  preserved its 1,476-byte CV v2 and required fresh approval for replacement.
  R7 and R9 recording doubles exercised simulated sends, charges and holds.
  Real transport and provider success are outside this evidence.
- Manual UI replay retained one job and five items. The delayed synthetic
  event at the 15-minute boundary passed time validation but was held for
  incomplete history coverage. An expired occurrence was refused.

## Local measurements

One warmup followed by three measurements per cell on synthetic data.
Seconds are median and observed range. SQL counts are calls per sample.
Memory is maximum sampled working set of the test host in MiB, including
its prior allocations, sampled every 20 ms. Four readers means elapsed
wall time for four concurrent authenticated requests and combined SQL,
not a per-request figure. Other rows time a single request. Requests use
FastAPI TestClient and isolated PostgreSQL. HTTP admission and the R9
local thread were exercised separately from these in-process measurements.

| Version | Rows | Workload | Median s | Min–max s | SQL | Peak MiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| R9 | 500 | R5 search | 0.106 | 0.101–0.118 | 8 | 160.4 |
| R9 | 500 | Four readers | 0.439 | 0.412–0.479 | 32 | 162.9 |
| R9 | 500 | Legacy preview | 0.109 | 0.094–0.139 | 9 | 162.8 |
| R9 | 10,000 | R5 search | 2.311 | 2.258–2.394 | 8 | 224.7 |
| R9 | 10,000 | Four readers | 10.065 | 9.879–10.144 | 32 | 353.7 |
| R9 | 10,000 | Legacy preview | 2.180 | 2.089–2.210 | 9 | 246.1 |
| R10 | 500 | R5 search | 0.102 | 0.100–0.102 | 8 | 160.4 |
| R10 | 500 | Four readers | 0.245 | 0.236–0.247 | 32 | 163.9 |
| R10 | 500 | Legacy preview | 0.065 | 0.063–0.070 | 9 | 163.8 |
| R10 | 500 | Rule preview | 0.094 | 0.080–0.106 | 27 | 164.6 |
| R10 | 500 | Rehearsal | 0.290 | 0.270–0.315 | 243 | 164.8 |
| R10 | 500 | Replay | 0.011 | 0.011–0.012 | 7 | 164.8 |
| R10 | 10,000 | R5 search | 1.055 | 1.009–1.094 | 8 | 225.3 |
| R10 | 10,000 | Four readers | 6.056 | 5.661–9.993 | 32 | 357.6 |
| R10 | 10,000 | Legacy preview | 2.733 | 2.562–2.819 | 9 | 256.0 |
| R10 | 10,000 | Rule preview | 3.194 | 3.012–3.290 | 27 | 263.7 |
| R10 | 10,000 | Rehearsal | 3.579 | 3.490–3.610 | 243 | 262.6 |
| R10 | 10,000 | Replay | 0.015 | 0.014–0.023 | 7 | 250.3 |
| R10 repeat | 500 | R5 search | 0.151 | 0.145–0.154 | 8 | 160.4 |
| R10 repeat | 500 | Four readers | 0.722 | 0.710–0.731 | 32 | 164.6 |
| R10 repeat | 500 | Legacy preview | 0.175 | 0.140–0.176 | 9 | 164.5 |
| R10 repeat | 500 | Rule preview | 0.213 | 0.194–0.215 | 27 | 165.4 |
| R10 repeat | 500 | Rehearsal | 0.595 | 0.523–0.805 | 243 | 165.5 |
| R10 repeat | 500 | Replay | 0.019 | 0.018–0.019 | 7 | 165.5 |
| R10 repeat | 10,000 | R5 search | 2.910 | 2.879–3.054 | 8 | 227.3 |
| R10 repeat | 10,000 | Four readers | 13.179 | 12.738–13.215 | 32 | 367.2 |
| R10 repeat | 10,000 | Legacy preview | 2.836 | 2.759–2.926 | 9 | 251.0 |
| R10 repeat | 10,000 | Rule preview | 3.441 | 2.492–5.326 | 27 | 258.0 |
| R10 repeat | 10,000 | Rehearsal | 3.680 | 3.671–3.801 | 243 | 257.9 |
| R10 repeat | 10,000 | Replay | 0.018 | 0.013–0.019 | 7 | 244.9 |

The R10 preview includes company, R7 route and evidence checks and saves a
receipt. The legacy preview lacks those checks. Neither preview created a
job. Seven rows had verified evidence in each R10 workload. Others lacked
complete history. Each new rehearsal includes inline R9 processing through
five review commits and completion. Per size and pass, four new jobs
including warmup produced 20 review items. Four replays produced no new
job or item. SQL calls remained constant across catalogue sizes with this
fixed number of cleared companies. The 243 calls include separate database
transactions, evidence, ownership, workspace marker and lease checks.
The count warrants profiling before increasing caps. It should not be
extrapolated to a catalogue with thousands of cleared routes. The evaluator
observed one R5 ranking for five drafts and none on recovery.

The two 10,000-row legacy medians were 25% and 30% above the earlier
R9 baseline. The unchanged single-search and concurrent workloads also
varied markedly across passes. To check this, a paired control loaded
the R9 rules module from de447f1 and the current one into two hosts
sharing the current dependencies, synthetic database and fixed clock.
This compares route versions within one process. It does not compare
entire installations. The legacy POST handler and ranking code were
unchanged. After a warmup per route, six pairs alternated order.

| Legacy POST, 10,000 | Median s | Min–max s | SQL | Peak MiB |
| --- | ---: | ---: | ---: | ---: |
| R9 route | 2.956 | 2.197–3.148 | 9 | 226.4 |
| R10 route | 2.980 | 2.450–3.077 | 9 | 226.4 |

All responses matched. R10 was slower in three pairs and faster in
three. The median difference was about 0.8%. The larger timing change
was not reproducible under this control. These short runs cannot establish
a production latency target. No ranker or held-out judgment was changed.
