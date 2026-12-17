# Regression baseline — Phase 0 LOCAL

Application baseline: `d1ea084b6347c0fa12b77b518a29bb863c726258`; branch `careerpilot-v2`.
Run date: 2026-12-17, Asia/Calcutta. The previous 558 selected tests were historical
preservation evidence. They were not substituted for the full-suite run below.

## Executed results

The complete rerun passed. Raw XML/logs remain ignored under
`private/phase0`; they are not release artifacts and include machine-specific paths.

| Check | Observed result |
| --- | --- |
| Fresh `uv sync --frozen --extra assistant --extra intelligence` | new repository-local Python 3.11.8 environment; 77 locked packages installed |
| Offline frozen sync and dependency compatibility | 77 packages checked; `uv pip check` passed |
| Exported Docker requirements versus uv.lock | both existing requirements locks match frozen exports, excluding generated comment headers |
| Initial Python AST syntax | 285 baseline files passed |
| Final Python AST syntax | 288 files passed, including three new test/tool modules |
| Ruff | `ruff check backend scripts` passed |
| JavaScript/CJS syntax | all nine tracked `.js`/`.cjs` files passed `node --check` |
| PowerShell parser | both tracked launchers parsed with zero errors |
| Offline rendering | `node backend/tests/workspace_language.cjs` passed; no browser-layout claim |
| Original suite collection | 1,725 cases, no collection errors |
| First full original-suite execution | 1,724 passed, 1 failed, 0 skipped, 0 deselected, 0 errors; 500.59 seconds |
| New Phase 0 characterization | 8 passed, 0 failed/skipped/deselected; latest targeted run 1.85 seconds |
| Complete rerun with Phase 0 tests | **1,733 passed; 0 failed, 0 skipped, 0 deselected, 0 errors; 549.39 seconds** |
| Final characterization and release-focused recheck | 23 passed, 0 failed/skipped/deselected; 0.93 seconds; overlaps the full suite |
| Release-boundary audit | 396 allowlisted files; no credential-pattern findings or unapproved Markdown links |

The first full run's only failure was
`test_independent_dashboard_ui.py::test_independent_dashboard_desktop_mobile`:
`FileNotFoundError` when creating `private/milestone2_readiness/independent_ui` because
its parent was absent. This is an existing clean-checkout fixture prerequisite. The
runner creates the ignored parent directory; the existing test/assertions were not edited.
No application bug fix or weakened assertion was introduced. Initial development of the
new characterization test also corrected its own dict-versus-object fixture access; it
was a new harness error, not a pre-existing application failure.

The retained warning is Starlette's TestClient/httpx deprecation warning. No dependency
upgrade was made to suppress it. Initial sandbox attempts could not download packages or
access Docker; scoped execution then completed those authorized prerequisites. An initial
`uv pip check` without an explicit writable cache also failed on cache permissions; the
same check passed with `--cache-dir private/cache/uv`. These are environment attempts,
not failed product test cases.

## Scope within the complete suite

The final collection contains **1,733** cases. Marker buckets are disjoint here:

| Marker bucket | Collected cases |
| --- | ---: |
| neither integration nor browser | 1,374 |
| integration only | 154 |
| browser only | 53 |
| both integration and browser | 152 |
| Total | 1,733 |

Thus the integration selection has 306 and browser selection 205, with overlap of 152.
Do not sum those overlapping selections. **113 database-dependent cases have no integration
marker**, so the nominal unit marker command is not database-free. The guarded runner
supplies PostgreSQL for every execution mode. Use one pytest process at a time against a
given disposable database; fixtures truncate shared tables.

Coverage exercised includes API/auth/validation, discovery and matching, all four migration
heads, canonical migration roundtrip/schema drift, browser mock portal submission/receipt,
desktop/mobile frontend, conversation context, typed/public provider privacy, fallback,
mock Gmail consent/drafts/sends/monitoring, campaign scope/budgets/attachments, contacts,
both follow-up policies, concurrent claims, replay, lost acknowledgement, crash recovery,
outbox publication and release sanitization. These are executable cases, not line-coverage
percentages. The per-file result appendix is generated from the final JUnit report.

## Reproduction from a clean local checkout

Requirements: Python 3.11, uv, Node, Git and Docker. Use this worktree/branch; do not recreate
the pre-V2 preservation checkout. `D:\CareerPilot-V2` is a junction to the existing Codex
worktree. Run from that directory. Do not supply an operator `.env`: the runner refuses it,
scrubs inherited provider/runtime variables and accepts only its dedicated test endpoint,
owner and purpose marker. The credentials below are disposable fixture credentials only.

```powershell
uv sync --frozen --extra assistant --extra intelligence --cache-dir private/cache/uv
uv pip check --python .venv/Scripts/python.exe --cache-dir private/cache/uv
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD/private/phase5/browsers"
.venv\Scripts\python.exe -m playwright install --only-shell chromium
docker run --detach --pull=never --name cp-v2-phase0-postgres --label careerpilot.purpose=phase0-disposable --publish 127.0.0.1:55436:5432 --tmpfs /var/lib/postgresql/data:rw,size=512m --env POSTGRES_DB=careerpilot_test --env POSTGRES_USER=phase0_test --env POSTGRES_PASSWORD=phase0-disposable-only postgres:17.12-bookworm
docker exec cp-v2-phase0-postgres pg_isready -U phase0_test -d careerpilot_test
docker exec cp-v2-phase0-postgres psql -U phase0_test -d careerpilot_test -c "COMMENT ON DATABASE careerpilot_test IS 'careerpilot-phase0-disposable';"
$env:TEST_DATABASE_URL = 'postgresql+psycopg://phase0_test:phase0-disposable-only@127.0.0.1:55436/careerpilot_test'
.venv\Scripts\python.exe scripts/v2_baseline.py collect
.venv\Scripts\python.exe -m ruff check backend scripts
node backend/tests/workspace_language.cjs
.venv\Scripts\python.exe scripts/v2_baseline.py full
```

Wait for `pg_isready` to succeed before setting the purpose marker. The pinned PostgreSQL
image was already present in this run; `--pull=never` deliberately fails if it is missing.
Provision that prerequisite explicitly in a new environment. Chromium's matching headless
shell was already present and was reused; fresh browser download was not claimed.
The runner validates host/port/name/current user/owner/purpose **before** migrations or
tests, initializes all four disposable chains and the UI output parent, and stores log/XML
reports in `private/phase0`. A mismatched target fails closed.

For selected checks (overlap with full-suite results; do not add counts):

```powershell
.venv\Scripts\python.exe scripts/v2_baseline.py unit
.venv\Scripts\python.exe scripts/v2_baseline.py integration
.venv\Scripts\python.exe scripts/v2_baseline.py browser
.venv\Scripts\python.exe scripts/v2_baseline.py targeted backend/tests/test_v2_baseline.py
.venv\Scripts\python.exe scripts/v2_baseline.py performance
.venv\Scripts\python.exe scripts/build_release_candidate.py --audit-only
```

The full-suite command already executes these marker groups. The separate marker commands
are reproduction options, not additional executions claimed in this report. Performance
resets synthetic public/planning tables only after the same disposable guard; run it after
pytest, not concurrently. Stop/remove only this test container after recording results:

```powershell
docker stop cp-v2-phase0-postgres
docker rm cp-v2-phase0-postgres
```

Do not use repository `scripts/test_selected.py` for this baseline: its legacy helper reads
root `.env`. Do not use ordinary Compose `up` as a shortcut; that also defines deployed-like
services and n8n. The original workspace working files and existing services were untouched.

## Environment and reproducibility limits

Python 3.11.8; uv 0.12.19; pytest 9.2.0; Ruff 0.17.6; Node 24.14.1;
Playwright 1.65.3; FastAPI 0.165.0; SQLAlchemy 2.0.58; Docker server 29.9.3;
PostgreSQL 17.12-bookworm. Windows host; Linux PostgreSQL container; memory-backed test data.
The frozen lockfiles were unchanged:

| File | SHA-256 |
| --- | --- |
| `uv.lock` | `eeb870acc33d21bb68a647afd3d3f59034993a0be97b3470d3e98d0a6ed31c04` |
| `requirements.lock` | `2fc40a87ac01a22ca0a5691f1dd35cb25cd1876b66b1330e053b9a9b6f94bba0` |
| `requirements-intelligence.lock` | `9d027169e2f1c676612599669b4d94645d31def64cf1cde7832d0becb86d58c9` |

No private model assets are present at `private/models/minilm/manifest.json`; actual ONNX
quality/latency was not rerun. Local Qwen, Groq, OpenAI and Google providers were tested
with fakes, not connected accounts/inference. No fresh hosted image deployment, Linux
browser watchdog compatibility, production migration/restore, live crawl, email delivery,
employer submission or active n8n schedule was verified. Those are deliberately outside
the authorized local baseline. Standalone operator verification scripts requiring private
launchers/accounts were inspected and not executed against existing deployments.

## Per-file results from the complete 1,733-test run

All counts below are disjoint. The earlier run and targeted eight-case runs overlap this
result and are not added to it. The shared fixture also validates mock Gmail message/thread
identity and an unverified `.invalid` contact in the eight-case targeted run.

| Test file | Passed | Failed/errors | Skipped | Summed case time (s) |
| --- | ---: | ---: | ---: | ---: |
| `test_api.py` | 6 | 0 | 0 | 0.606 |
| `test_application_domain.py` | 303 | 0 | 0 | 0.233 |
| `test_application_policy_v2.py` | 18 | 0 | 0 | 0.017 |
| `test_application_postgres.py` | 25 | 0 | 0 | 7.407 |
| `test_approved_import.py` | 1 | 0 | 0 | 0.001 |
| `test_assistant_workspace.py` | 9 | 0 | 0 | 6.629 |
| `test_browser_inspection.py` | 44 | 0 | 0 | 10.523 |
| `test_browser_local.py` | 27 | 0 | 0 | 19.496 |
| `test_browser_submission.py` | 47 | 0 | 0 | 193.649 |
| `test_browser_worker.py` | 46 | 0 | 0 | 96.401 |
| `test_campaign_activation.py` | 4 | 0 | 0 | 0.193 |
| `test_campaign_attachments.py` | 4 | 0 | 0 | 0.800 |
| `test_campaign_authorization.py` | 20 | 0 | 0 | 0.014 |
| `test_campaign_budgets.py` | 18 | 0 | 0 | 3.453 |
| `test_campaign_contact_discovery.py` | 7 | 0 | 0 | 0.001 |
| `test_campaign_cycle.py` | 1 | 0 | 0 | 1.744 |
| `test_campaign_execution.py` | 13 | 0 | 0 | 27.377 |
| `test_campaign_followups.py` | 24 | 0 | 0 | 0.698 |
| `test_campaign_monitoring_contacts.py` | 25 | 0 | 0 | 0.550 |
| `test_campaign_operational.py` | 7 | 0 | 0 | 0.453 |
| `test_campaign_outreach.py` | 5 | 0 | 0 | 1.089 |
| `test_campaign_product_host.py` | 4 | 0 | 0 | 2.129 |
| `test_campaign_renewal.py` | 6 | 0 | 0 | 1.314 |
| `test_campaign_worker.py` | 6 | 0 | 0 | 16.860 |
| `test_company_discovery.py` | 5 | 0 | 0 | 0.001 |
| `test_controlled_discovery_verification.py` | 28 | 0 | 0 | 0.280 |
| `test_controlled_gmail_draft.py` | 38 | 0 | 0 | 0.982 |
| `test_controlled_import.py` | 18 | 0 | 0 | 0.480 |
| `test_controlled_outreach_executor.py` | 78 | 0 | 0 | 7.474 |
| `test_conversation_context.py` | 21 | 0 | 0 | 0.026 |
| `test_dashboard.py` | 7 | 0 | 0 | 23.973 |
| `test_discovery_cache.py` | 2 | 0 | 0 | 0.002 |
| `test_discovery_expansion.py` | 42 | 0 | 0 | 0.051 |
| `test_discovery_expansion_postgres.py` | 5 | 0 | 0 | 0.698 |
| `test_discovery_pilot.py` | 9 | 0 | 0 | 0.315 |
| `test_discovery_recovery.py` | 16 | 0 | 0 | 0.152 |
| `test_discovery_review.py` | 36 | 0 | 0 | 2.300 |
| `test_draft_preparation.py` | 19 | 0 | 0 | 0.011 |
| `test_final_integration.py` | 6 | 0 | 0 | 3.367 |
| `test_first_application_pilot.py` | 38 | 0 | 0 | 5.368 |
| `test_form_compatibility.py` | 30 | 0 | 0 | 3.955 |
| `test_general_controls.py` | 7 | 0 | 0 | 6.868 |
| `test_gmail_compose_consent.py` | 15 | 0 | 0 | 0.020 |
| `test_gmail_controlled_read.py` | 13 | 0 | 0 | 0.008 |
| `test_gmail_readonly_oauth.py` | 26 | 0 | 0 | 0.022 |
| `test_google_readonly.py` | 28 | 0 | 0 | 0.048 |
| `test_greenhouse.py` | 19 | 0 | 0 | 0.023 |
| `test_historical_review.py` | 21 | 0 | 0 | 0.400 |
| `test_incremental_contacts.py` | 38 | 0 | 0 | 0.106 |
| `test_independent_dashboard_ui.py` | 1 | 0 | 0 | 8.133 |
| `test_independent_executor.py` | 30 | 0 | 0 | 45.141 |
| `test_investigation.py` | 11 | 0 | 0 | 0.011 |
| `test_local_chat_recovery.py` | 6 | 0 | 0 | 0.256 |
| `test_local_qwen.py` | 14 | 0 | 0 | 0.012 |
| `test_matching.py` | 33 | 0 | 0 | 0.213 |
| `test_milestone2_public.py` | 5 | 0 | 0 | 0.109 |
| `test_operational_readiness.py` | 17 | 0 | 0 | 10.376 |
| `test_outreach.py` | 168 | 0 | 0 | 0.461 |
| `test_outreach_every_day.py` | 14 | 0 | 0 | 3.430 |
| `test_outreach_postgres.py` | 27 | 0 | 0 | 5.693 |
| `test_outreach_stages.py` | 16 | 0 | 0 | 3.162 |
| `test_passive_dynamic.py` | 34 | 0 | 0 | 8.862 |
| `test_portal_routing.py` | 12 | 0 | 0 | 0.006 |
| `test_portfolio_release.py` | 15 | 0 | 0 | 0.289 |
| `test_postgres.py` | 6 | 0 | 0 | 1.313 |
| `test_product_completion.py` | 9 | 0 | 0 | 0.880 |
| `test_product_dashboard.py` | 7 | 0 | 0 | 2.360 |
| `test_readiness_dashboard.py` | 11 | 0 | 0 | 0.563 |
| `test_server_vault_boundary.py` | 2 | 0 | 0 | 0.011 |
| `test_sheets_live_sandbox.py` | 8 | 0 | 0 | 0.011 |
| `test_standing_discovery.py` | 6 | 0 | 0 | 0.271 |
| `test_v2_baseline.py` | 8 | 0 | 0 | 0.221 |
| `test_workflow.py` | 2 | 0 | 0 | 0.007 |
| `test_workspace_chat_actions.py` | 31 | 0 | 0 | 2.344 |
| `test_workspace_live_catalog.py` | 5 | 0 | 0 | 0.581 |
