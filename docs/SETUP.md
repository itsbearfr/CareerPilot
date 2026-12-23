# Setup and safe demonstration

Requirements: Python 3.11, uv, Git and Docker Compose. Install prerequisites yourself or explicitly
authorize their installation. Never reuse an operator's production `.env` or database for a demo.

From a fresh checkout:

```powershell
uv sync --frozen --extra assistant --extra intelligence --cache-dir private/cache/uv
.venv\Scripts\python.exe scripts/init_env.py
docker compose up -d postgres --wait
.venv\Scripts\python.exe scripts/local_mvp.py --initialize-disposable
.venv\Scripts\python.exe scripts/local_mvp.py --serve --port 8013
```

The demo initializes only `careerpilot_mvp_test`. Open `private/mvp-8013/OPEN_DASHBOARD.html`.
On Linux use `.venv/bin/python`. The private launcher contains an access token: do not publish it.
The fictional dashboard does not reproduce the owner's private deployment or populate real records.
The separate research workspace script expects operator-provisioned read-only production bindings;
do not run it expecting included credentials. Model providers require independent configuration.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest backend/tests/test_incremental_contacts.py backend/tests/test_campaign_contact_discovery.py backend/tests/test_campaign_monitoring_contacts.py -m "not integration" -q
node backend/tests/workspace_language.cjs
```

The Node check tests text rendering, not browser layout. PostgreSQL integration tests require
the dedicated disposable databases and environment configuration enforced by their fixtures.
Browser tests require an installed Playwright-compatible browser. Never point these tests at
the production ledgers. No full-suite run is implied by the commands above.

## Docker and production preparation

`docker-compose.yml` provides the development services. `Dockerfile.hosted` and
`config/hosted.compose.yml` retain the prepared Linux deployment path. Read each configuration
before running it; do not activate n8n workflows or live sources by importing files alone.
Production requires separate private runtime inputs, restricted database roles, correct migration
targets, verified backups/restoration, authenticated access, current OAuth and an explicit campaign.
Keep external-action STOPs active until those requirements and destination permissions pass.

Paid hosting and paid inference are optional decisions, not included services. Local operation
requires an awake, online host. Restore plans must preserve accepted receipts and uncertainty;
never restore old state and resend an already accepted or uncertain operation.

## Preserved launchers and tests

`scripts/open_research_workspace.ps1` and `scripts/start_local_qwen.ps1` require separately
provisioned private configuration and assets. They are operator launchers, not clean-demo
bootstrap commands. Do not run them against an existing deployment during development.

Regression anchors additionally include `test_conversation_context.py`,
`test_outreach_every_day.py`, `test_workspace_chat_actions.py`, and `workspace_language.cjs`.
Use an isolated PostgreSQL container with its own loopback port and disposable
`careerpilot_test` database; never reuse the operator database or environment file.

## V2 development on Windows or Linux

After setting up the locked dependencies and building the frontend, follow the [local workbench guide](v2/LOCAL_WORKBENCH.md). Run the disposable launcher from an environment without operator configuration. Its startup check and connected smoke test are independent of a live account or installed broker.

## Student rehearsal

Start at the [R12 Windows runbook](v2/R12D_RELEASE_READINESS.md). Use a separate clean directory with the lock files, Python 3.11, PostgreSQL 17 local binaries, installed browser revisions and Node 22.12 or newer. The script selects its own loopback databases and creates temporary fixture identities. Do not provide operator settings. See [offline quality](v2/R12C_EVALUATION_AND_CI.md) for test selection and exit codes.
