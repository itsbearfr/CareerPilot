# R9 · Local background work and recovery

## Scope

Parent `c6c70ec81603d98e31e390d504b5df60f7c00349` on `careerpilot-v2`. This is the background-worker and recovery scope in section 5 of MASTER_PROMPT.md. The earlier Phase 9 inventory API remains compatible. Scope ends before the automation builder. No deployment, schedule, account setup, broker activation or real execution is part of this checkpoint.

R8C could count vacancies, Studio items and notices through `/tasks`. It could perform a confirmed import, publish a reviewed document or hand an explicitly approved rehearsal to R7 during the original request. Those operations did not have durable, separately inspectable job progress. R9 adds the following work in connected Aurora.

| Entry point | Canonical operation and boundary |
|---|---|
| Companies or Discover → source review → Preview import → Queue reviewed import | Validate the same manual capture and confirmation digest as the synchronous import, then check the planning version again before ingest. It never dereferences a URL. No live board or pilot can be queued. |
| Companies → Local jobs → Create local digest | Make one workspace digest of previously unread capture and board-change events. The digest has counts by kind. The original source history retains the details. No recipient or external notification exists. |
| Résumé Studio → saved version → Queue reviewed export | Use the R8 saved version, binding and renderer. The existing service checks the role, profile and original. All four formats become available together. No approval or attachment changes. |
| Explicit simulation command in an isolated R7 host | Require a separately approved simulation and the recording-only runtime. Record the intent before handing off synchronously to the original R7 executor. The ordinary UI and broker have no dispatch capability. Approval, recovery, reconciliation and application submission cannot be queued here. |

The existing immediate controls remain available. Run the demo and standalone checks sequentially because they use fixed local test ports. A failed import requires a new preview against the current version. A cancelled operation stays cancelled on duplicate delivery. Use the original manual flow for a fresh decision. An existing export always refers to its retained bytes. No scheduler, model cache or remote source was added.

## Try it locally

From Windows PowerShell with the existing Python 3.11 environment, built UI, local PostgreSQL 17 tools and installed Chromium cache, run each command separately. The demo creates and removes a loopback test cluster. Use fictional inputs only.

```powershell
Set-Location -LiteralPath D:\CareerPilot-V2
$env:PYTHONUTF8 = '1'
$env:npm_config_offline = 'true'
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path private/phase5/browsers).Path
& .\.venv\Scripts\python.exe scripts/workbench_demo.py --check --jobs inline
& .\.venv\Scripts\python.exe scripts/workbench_demo.py --check --jobs local
& .\.venv\Scripts\python.exe scripts/workbench_demo.py --jobs local
```

Use the temporary launch file printed by the demo and open Aurora in that browser. In Companies, open the watchlist and source review. Enter Fictional lab, Synthetic data intern and `https://example.invalid/intern`. Preview the listing, confirm the background import and inspect Local jobs. Create a digest from the new notice. Stop the interactive demo with Ctrl+C. It deletes its own temporary workspace. A new demo creates a new database. The recovery tests deliberately reopen a host over the same fixture before cleanup.

For automated checks, the browser command uses a separate short-lived server. The recovery command uses only the R7 recording fixture.

```powershell
& .\.venv\Scripts\python.exe scripts/verify_jobs.py --check browser
& .\.venv\Scripts\python.exe scripts/verify_jobs.py --check recovery
& .\.venv\Scripts\python.exe scripts/studio_handoff.py
& .\.venv\Scripts\python.exe scripts/evaluate_outreach.py
```

For the optional adapter, this checkout already had an isolated package directory. Leave this check out on machines without the locked optional libraries. The test uses Celery eager mode and a memory transport. It prohibits socket connects. No Redis process is needed.

```powershell
$prior = $env:PYTHONPATH
try {
    $env:PYTHONPATH = (Resolve-Path private/remaining/opt/Lib/site-packages).Path
    & .\.venv\Scripts\python.exe scripts/verify_jobs.py --check celery
} finally {
    $env:PYTHONPATH = $prior
}
```

In an already verified disposable pytest environment, run `& .\.venv\Scripts\python.exe -m pytest -q backend/tests/test_r9_workers.py`. The separate project test runner used here creates its own loopback cluster and verifies the directory, database name, server, owner and marker before test migrations. No persistent migration was applied.

## Delivery, ownership and recovery

- `worker.py` retains the original inventory endpoints and lease helpers. `jobs.py` implements API admission, relay and polling. `job_queue.py` owns job metadata, logical identity, fencing and cancellation. `job_work.py` reloads workspace records and calls the domain services. `JobPanel.vue` is shared by source review and Studio. The existing client still checks the session and workspace stamp after reading a response.
- A workspace-specific `PlanningState` row named `job-outbox-v1` stores the bounded queue, delivery markers and digest acknowledgements. The approved input or version references reside in private pending rows. A PostgreSQL transaction commits both before publication. A short advisory lock protects the queue separately from the main planning revision. When both are needed the planning lock comes first. Existing QueueOutbox and CommunicationOutbox rows require real domain identities. They retain their original writers, consumers and constraints. No placeholder application, recipient or approval is created for local work.
- The queue ID covers authenticated workspace scope, queue, resource binding and revision. A reviewed capture includes its source preview hash and planning version. The document resource covers the saved version, its binding and rendering template version. The binding already contains profile, opportunity and evidence identities. The digest covers the event snapshot. The rehearsal uses the R7 operation ID. There is no cache of model responses or personal artifacts in Redis. The only task arguments are a digest and an integer. Celery has no result backend, automatic task retry or publish retry. Messages provide a lookup hint only.
- The original workspace session or the validated operator binding is required. Member work uses its host context with membership checks at consumption and commit. The operator-only optional consumer rejects document and executor work. Source jobs process a previously reviewed capture locally. They cannot select a provider, initiate a fetch, override a cooldown, consume a pilot receipt or contact an employer. Existing R4 provider throttles and R7 capacity and STOP checks remain authoritative.
- Inline mode runs synchronously. Local mode has three worker threads and at most six outstanding submissions per process. A database claim permits one active lease per workspace and queue. The ledger holds up to 500 logical jobs. Reaching the bound refuses new jobs. There is no automatic retention purge. The local digest scans at most 200 source notices and 200 board alerts. The UI reads pages of 20 jobs and checks active work every two seconds for up to 30 requests per refresh. Reading status never executes work.
- Safe work has a 60-second claim and three attempts, with exponential delay and deterministic jitter on transient failures. Cancellation and completion compete for the same fence. A lost or expired claim cannot commit the domain update. The local deadline fences publication and does not forcibly kill a Python thread. Standalone Celery uses 50/60-second soft/hard limits. Database waits are bounded on the job lock. Incomplete files are never exposed through the export manifest. As in R8, a rolled-back export can leave an unreferenced complete private file.
- The relay first reserves a 30-second delivery window. Safe redelivery uses the same job key and a maximum of six publication windows. An unavailable publisher can fall back inline. A missing acknowledgement may mean the broker accepted the task, so a late message must still acquire the same lease. When the window or a safe claim expires, refresh Local jobs and choose Resume job or, in broker mode, Finish locally. A busy queue or transient error shows the next eligible time. There is no periodic poller making recovery decisions. Terminal failures, tampered data and stale inputs require review.
- Executor requests never enter that relay. The recording-only R7 handoff checks the selected package and approval and leaves the ledger in charge of dispatch. Unknown outcomes and expired dispatch markers display a hold. Neither a duplicate POST, a new message ID nor heartbeat loss creates a second executor. Inspect the original review and its ledger for reconciliation. A historical interrupted job remains a record of that attempt.

## Flags and rollback

The demo accepts `--jobs inline` or `--jobs local` and otherwise uses the legacy path. The connected host setting `CAREERPILOT_LOCAL_JOBS` accepts `inline`, `local` or `broker` and defaults to disabled. Broker publishing separately requires a host-injected publisher or `CAREERPILOT_JOB_PUBLISHER=1` on an explicitly bound disposable operator host. The fixed internal transport and existing optional `local-workers` Compose profile are isolated from the default launch. The profile requires a separately provisioned marked database reachable on its internal network. It exposes no Redis port. The consumer checks the expected driver, endpoint, database name, role, owner, marker and operator scope. The role must be `phase0_test`. No production connection is supported.

To roll back, start the local demo without `--jobs`. For an opt-in host remove its job and publisher flags or set `CAREERPILOT_LOCAL_JOBS=disabled` before local startup. Leave the optional worker profile off. Existing inventory, immediate capture, manual Studio and R7 review remain available. The new routes refuse work and the job panel disappears. No schema downgrade or deletion is required. Re-enabling against the same authorized database preserves receipts, jobs and holds. A job already inside the R7 execution boundary must be reconciled there.

## Local verification

- R8C started with 2,212 recorded Python test identities, 14 frontend tests and 15 Playwright scenarios. Before runtime changes, 70 selected ownership, worker, execution and Studio tests passed. The first three R9 tests failed against the old code on the absent API and consumer.
- The final full suite passed 2,230 tests in 1,239.37 seconds. All 2,212 R8C identities matched, plus the 18 new R9 tests. No skips, failures, errors or attempted non-loopback connections. The prior Starlette TestClient deprecation warning remains. The 565 integration and 211 browser markers overlap by 158 cases. The targeted run of 18 R9 cases overlaps with the full suite. Existing R2 application and outreach races cover independent STOPs, fencing, uncertain effects and charge preservation. The new cases exercise duplicate messages, competing workers, a dropped publish, missing delivery, authorization, backoff, cancellation at commit, staged input tampering, digest replay, safe recovery, expiry and exact exports.
- All 15 Vitest tests and all 15 Playwright scenarios passed, including all R8C identities. The new component test keeps the status response identical and verifies the 30-request limit and absence of mutations. Lint, frontend formatting, type check, build and Ruff passed. All 11 touched Python files passed formatting. The eight older formatting findings remained byte-identical. No software was installed.
- The two additional connected journeys used dark desktop at 1440 CSS pixels and light phone at 390. Keyboard controls confirmed a reviewed listing and generated a digest with exactly one new notice. Each opened a saved Studio version, queued its export and matched the PDF digest to the manifest. Cross-account inspection, cancellation, resume and download were denied. Switching the browser session while a response was buffered expired the page. Axe found no violations in the job region and the page did not overflow. In a separate probe, revoking a synthetic membership after processing but before commit rolled back the import and its notice. No success was recorded, the old login was refused and the lease remained fenced. The earlier synchronous journey passed both with jobs off and with local background work enabled.
- The recording-only execution probe used three explicitly approved R7 scenarios. Concurrent requests for one package shared one effect. The next request was interrupted before handoff and made no attempt. The third lost the acknowledgement after recorded acceptance. The last two stayed held after host restart, with two total simulated attempts, two capacity charges, one confirmed receipt and no application, delivery or external outbox entry. The R7 monitoring evaluator passed again. The R8 handoff rehearsal retained the original 1,476-byte CV v2 and original package and required fresh approval for the separate revision 2.
- The isolated Celery 5.7.0 adapter used eager mode with a memory transport and the already installed Redis 7.4.1 Python client. A separate PostgreSQL probe through the same operator binding completed an import and a digest with one duplicate delivery and one notice. A child Python process exited with code 86 after committing a safe claim. The host observed zero initial effects, advanced the test clock beyond the lease and recovered once on the second attempt. Late delivery did not change the notice count.
- Early checks caught a synthetic edit with no stable provider ID, an unbound Vue template reference, an incorrect heading level and a browser route callback argument mismatch. These were corrected and rerun. The compatibility demo and process-crash probe initially contended for the same disposable port. Both passed separately. Run the local commands sequentially.

The results cover local fixtures only. The live Redis transport, Compose deployment, remote worker connectivity, independent provider limits and production capacity remain unverified. Static checks confirmed the separate Compose profile, internal network, absence of published ports and absence of an executor consumer or scheduler. No persistent service or schedule was activated. No real CV, mailbox, provider, external application or employer was accessed. No package was published. No live source was run. The 18 audit files were kept unchanged and untracked. R10 and later changes are outside this checkpoint.
