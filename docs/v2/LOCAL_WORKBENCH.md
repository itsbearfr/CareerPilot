# CareerPilot V2 local workbench

This branch extends the authenticated simulation dashboard. It is for synthetic data. It has no new delivery, booking, billing or application authority. The original HTML workspace, profile migrations, campaign executor, STOP checks, outboxes, calendar settings and launcher remain in place.

## Run a disposable demo

Use a clean checkout without an operator environment file. Prerequisites are Python 3.11, the locked project environment with assistant, intelligence and development extras, Node 22.12 or newer with the existing frontend lockfile, a production frontend build, and PostgreSQL 17 client and server binaries. Put the PostgreSQL bin directory on PATH. The Windows launcher also recognises the existing repository-private PostgreSQL runtime. The interactive demo does not need Redis, a model, API keys, or a browser extension.

From the repository root on Windows PowerShell, after these prerequisites are present, run

```powershell
& .\.venv\Scripts\python.exe scripts/workbench_demo.py
```

From Linux, run as an unprivileged user

```sh
.venv/bin/python scripts/workbench_demo.py
```

Open the temporary OPEN.html path printed by that command. Click the local link once and visit [the connected UI](http://127.0.0.1:8017/v2/) in the same browser. This sign-in link is private and temporary. Never share or commit it. Start with My profile, confirm fictional facts, then go to Companies. The empty connected catalogue is intentional. Demo cards in the existing preview remain separate.

Use Ctrl+C in that terminal for clean shutdown. The launcher stops the cluster it started in a unique temporary directory under private and discards the directory, including the launcher. It binds only to loopback on ports 45438 and 8017. If interrupted by a forced process kill, verify the exact data directory and server identity before stopping that specific temporary cluster. Never stop a system database to free a port. Do not store real documents or use a persistent database for this demo.

The launcher accepts `--check` for initialization and shutdown, `--referrals` to include the optional consent form, or `--smoke --referrals` to drive a synthetic connected journey in an already provisioned Chromium and exit. The smoke test blocks other origins. The normal demo supports no background execution.

### Try a complete local journey

1. Confirm the skill Python under My profile. Add a project and its confirmed supporting facts. In Companies, watch a fictional company without importing a vacancy. Review desk now offers a general enquiry for the watched company. Its presence alone never creates a job.
2. In Companies, open Structured import, paste the array below, preview it and confirm. The URL is inert. Choosing a source label records provenance and does not verify an external provider.
3. In Discover, open Personalised search. Try backend, remote, India, 2028, INR and 25000 per month. Inspect the review and excluded groups. Save a search by name or leave it unnamed. In the assistant ask for remote backend internships, then only remote ones, compare the first two and draft for the second company. Changing evidence requires a new search.
4. Choose a listing in Review desk. Preview an enquiry, edit it, preview again and keep it locally. Check the recipient, contact basis, selected CV fingerprint and holds. A portal-only entry supports a cover letter. A proposal in chat cannot send or approve anything.
5. In Studio, compare confirmed evidence, select individual lines, save and restore the selection, then download a draft. Existing applications and approved CV bytes remain independent. Verify the output before reuse. PDF export rejects characters missing from the bundled font. DOCX and Unicode LaTeX are alternatives. The TeX source uses fontspec.
6. Interpret the example in Rules. Review the filters, save inactive, simulate twice, then pause. The acceptance example requires company history. Unconnected history holds draft preparation even on well-paid jobs. No scheduler is activated. In Insights, paste one dated reminder with a timezone offset and another without a date. Only resolved events can be exported. Interview practice is for preparation.
7. With the referrals option, record voluntary consent for a fictional contact, save a private draft and record withdrawal. This removes the draft and reminder and holds further changes for the previous key.

```json
[
  {"company":"Sample Horizon","title":"Backend intern","application_url":"https://jobs.example.invalid/one","work_mode":"remote","countries":["India"],"graduates":[2028],"required_skills":["Python"],"amount":30000,"currency":"INR","period":"month"},
  {"company":"Sample Valley","title":"Backend intern","application_url":"https://jobs.example.invalid/two","work_mode":"remote","countries":["India"],"graduates":[2028],"route":"portal_only"}
]
```

## Storage, trust and compatibility

```text
local browser → existing private dashboard session → authenticated Aurora router
   → operator planning revision / workbench records
      → source aliases, watches, queries, feedback, previews, tasks, rules and events
   → profile snapshot and approved fact references → independent studio drafts
   → assisted application projection → activity and review summaries
legacy campaigns → original permission, verification, quota, STOP and receipt ledgers
isolated account sandbox → separate membership-bound records, no implicit operator mapping
```

No new Alembic head is required. Workbench writes use the existing planning transaction lock and optimistic version. A stale request returns 409. Refresh before previewing again. Draft integrity includes job evidence, profile revision and attachment fingerprint. Edited text is unverified until reviewed. This is a single-operator store and its revision can change after writing a search. A cache or a broker response is never proof of an external outcome. Operator activity is not imported into a new account by default.

The local endpoints share the existing protected `/api/v2/aurora` prefix. Request bodies use strict typed schemas in `backend/app/workbench`. Mutations and POST previews take the current planning `version`. Profile, application, assistant and approved execution routes preserve their earlier contracts.

| Endpoint | Contract and scope |
|---|---|
| GET and POST /sources, PUT /watch | Reviewed public captures, source coverage and alerts. Confirm with exact batch fingerprint. Watch companies with dated evidence. |
| GET and POST /ranking, PUT /feedback | Saved and recent typed specs. Return ranked, review and excluded groups. The limit applies per group. No automatic learning. |
| GET and POST /desk | Private job and company enquiry options. Preview, keep with matching binding, or pause. |
| POST /studio | Current evidence, saved selections and download bytes encoded as base64. No base CV mutation. |
| GET /tasks, POST /tasks/{queue} | Bounded inventory snapshot and inline counts. No executor admission. |
| GET and POST /rules | Templates, compiled terms, revisions, inactive previews, simulations, cancellation, pause and return to inactive. |
| GET /insights, POST /reminders, GET /events.ics, POST /practice/{key} | Rolling 1, 7 or 30 day window, explicit-offset event inbox, local file export and role practice. |
| GET /health | Local count summary and correlation ID. Broker and remote provider disabled in this host. |
| GET and POST /referrals | Present only when the host explicitly enables local referrals. |

## Build and regression checks

Use the checkout's existing locked environments. Provisioning missing software is a separate operation. CI definitions are manual only. For the commands below set `PYTHONPATH` to `backend` and use the project interpreter. On PowerShell use `$env:PYTHONPATH='backend'` and `& .\.venv\Scripts\python.exe` in place of `.venv/bin/python`. Use the repository's existing setup guide for the disposable regression database and test browser. Never point a test URL at operator data.

```sh
export PYTHONPATH=backend
.venv/bin/python -m ruff check backend scripts
.venv/bin/python -m pytest -q backend/tests/test_workbench.py -m 'not integration'
.venv/bin/python -m app.workbench.benchmark
node backend/tests/workspace_language.cjs
node backend/tests/capture.mjs
cd frontend
npm run lint
npm run typecheck
npm run format:check
npm run test
npm run build
npm run test:e2e
cd ..
.venv/bin/python scripts/workbench_demo.py --smoke --referrals
.venv/bin/python scripts/build_release_candidate.py --audit-only
```

For the full matrix, use the marked disposable cluster, the separate migration targets and local Chromium paths described in the baseline instructions. Run `.venv/bin/python scripts/v2_baseline.py full` on the standard guarded endpoint. The development harness used equivalent isolated ports where the standard one was unavailable. CI runs the equivalent pytest suite in an ephemeral service. Never run the full suite on a production URL.

## Optional components and rollback

- The workbench loads only on the existing authenticated connected simulation mount. Disable that mount to resume the original interface. No migration rollback is needed. Preserve a private, access-controlled database and associated document backup before any future upgrade. Validate a restore on a separate test service first. Do not distribute launcher data, screenshots, object bytes or model caches.
- The main environment remains unchanged. The optional isolated Python package versions tested locally are recorded in `requirements-workbench.lock`. The default assistant uses deterministic local tools. A host with the optional library may opt into `CAREERPILOT_LOCAL_GRAPH=1`. Leave external tracing off. Remove the flag to return to the default. The example demo strips inherited operator settings.
- `CAREERPILOT_LOCAL_MINILM=1` requires already present pinned MiniLM assets in private/models/minilm. No startup download. Disable to remove optional vector choices. Compare with `python -m app.workbench.benchmark --embeddings` only after verifying the local assets. No model weights belong in Git.
- The standalone compose.workbench.yml profile local-workers is disabled. It also requires a separately prepared, marked ephemeral inventory-db database on its isolated network. There is no published broker port. Inventory workers consume only IDs and revisions. Safe jobs have leased attempts with bounded delay. Only the original executor can adjudicate campaign actions. Held or uncertain outcomes require reconciliation. Drain safe jobs, stop that isolated profile and use inline inventory to roll back. Do not retry an uncertain message on restart.
- Account storage requires a host-provided verified session map and membership set plus explicit enablement. There are separate in-memory and PostgreSQL adapters. The latter binds a verified account and workspace to a dedicated planning row and checks the owner on each access. Do not expose it as hosted authentication. The extension is source only and uninstalled. Its popup stages selected text for manual review in Companies. No server access, form submission or history ingestion. Remove the package to disable it. The local referrals flag is `CAREERPILOT_LOCAL_REFERRALS=1` in a test host. Remove it to hide the endpoint. Existing opt-out records must be retained.
- In an isolated branch, undo code checkpoints in reverse dependency order, beginning with Phase 14 and ending with Phase 4, using the commit list in the verification record. Restore each checkpoint's manifest with its code. Do not reset shared history or alter existing application ledgers. The reference for pre-workbench behavior is f2c968bc7bf883962906f09a4e3a021b6a6bf4fd.

See [the verification record](LOCAL_VERIFICATION.md) for measured results and limitations.

## R4A · Recorded employer boards

The default remains off. With the existing locked dependencies, built-in PostgreSQL runtime and Chromium already present, use PowerShell in the clean worktree.

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2'
$env:npm_config_offline = 'true'
Push-Location frontend
try {
    & npm.cmd run build
    if ($LASTEXITCODE) { throw 'Aurora build failed' }
} finally { Pop-Location }
& .\.venv\Scripts\python.exe scripts\workbench_demo.py --recorded-boards
```

Open the printed private OPEN.html, sign in and visit http://127.0.0.1:8017/v2/#/discover in that browser. Open **Sources**. The recorded registry contains only `demo-greenhouse` from `config/sources.json` and `synthetic-lever` and `synthetic-ashby` from `config/sources_expansion.example.json`. The HTTP transport uses synthetic robots policy and existing provider fixtures. It cannot reach the Internet. No candidate profile, JSON paste or database edit is required.

1. Under **Watchlist and source review**, watch **CareerPilot Synthetic Demo**. Close that subsection. A watch can exist without a board or a vacancy. It grants no provider permission.
2. Choose that company's Greenhouse board and press **Refresh now** once. Read its timestamp, coverage and outcome. Expand **Watched vacancies**. The two synthetic posts each qualify once. Opening another board does not refresh it.
3. Close Sources and search for **Software Engineering**. Ask the local assistant for Python internships with Alt+J. Bookmark the engineering role, reload and check Saved. These bookmarks last for the life of the database. Ctrl+C removes this demonstration cluster and its private directory. A new demo launch deliberately starts empty.
4. After cooldown a deliberate repeat should add no notices. Earlier listings remain available after a failure. Read the warning, check the last full check time and verify availability independently. A rate limit can postpone the next attempt. Cancel fences the write even if a GET already left. After a crash let the lease expire, inspect status and issue a new deliberate operation only when eligible. A policy denial needs source review. Never clear a block to get around a denial.
5. For a company without an approved board, use **Watchlist and source review → Import a listing** only with permitted content. Preview and confirm through the existing manual workflow. A source label on an import provides no retrieval authority.

### Host configuration boundary

Only a connected, isolated dashboard can be given `boards`. Keep it absent to disable. Supply a separate validated `BoardAccess` at construction for each approved workspace. R2A selects the engine, membership, session and private directory. No UI action changes registry entries. The recorded factory requires fixture-mode sources and an in-memory transport. The future real path also requires an enabled host, explicit permitted IDs, live mode and live flag, reviewed provenance and a permission reference. These are independent of watchlists. Tracker data remains blocked for written permission and denied boards stay blocked. No real registry is activated by this launcher. See the [verification and approval boundary](R4A_DISCOVERY_REPORT.md).

To run the connected verification separately with the same built assets, stop the demo first and use the following command. It creates its own loopback databases and writes synthetic, ignored screenshots.

```powershell
& .\.venv\Scripts\python.exe scripts\board_smoke.py
```

## FreeHire India preparation

The regular workbench has no personal search grant. For local verification on the prepared Windows host, use the built frontend, installed Chrome and the existing disposable database harness.

```powershell
& .\.venv\Scripts\python.exe .\scripts\freehire_pilot.py --describe
& .\.venv\Scripts\python.exe .\scripts\freehire_pilot.py --rehearse
```

The first command prints the review, URLs, fingerprint and receipt status without issuing a request. The second runs synthetic isolated Aurora journeys with in-memory HTTP responses. Neither consumes the personal operation. The existing `--recorded-boards` demonstration remains separate.

A personal launch needs a separate decision for the exact operation in [R4B readiness](R4B_PILOT_READINESS.md). Do not reuse approval after any scope change. Stop on a spent receipt, uncertain outcome or missing evidence. Leave the receipt intact.
