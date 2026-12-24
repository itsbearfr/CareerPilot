# CareerPilot on one Windows computer

## Try the student workspace

Use the prepared checkout with its locked Python environment, built frontend, local PostgreSQL 17 tools and installed browser. Close any other CareerPilot demo first. In Windows PowerShell run

~~~powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2'
$env:PYTHONUTF8 = '1'
$env:npm_config_offline = 'true'
& .\.venv\Scripts\python.exe -B .\scripts\rehearse_student.py --demo --seconds 300
if ($LASTEXITCODE) { throw 'The disposable rehearsal did not finish cleanly.' }
~~~

1. Within two minutes choose **Sign in to the local demo** and **Study 1**. This is an empty practice workspace with synthetic listings. Use fictional information.
2. In Profile review facts and preferences separately. In Studio inspect the uploaded document, correct the text and confirm evidence before using it. A project claim needs support even if an employer asks for it.
3. Open Discover. Try a role or skill, inspect the compensation period and work authorization, then save roles. In the assistant ask to compare the first two results. Check the company and role before choosing a CV. If the list changed, return to the original conversation.
4. Review the version, recipient and attachment before approving anything. A company enquiry, unsent draft, tracked application and submission each mean something different. Opening a portal supplies no submission evidence. No operational send or submission is available in this exercise.
5. In Automations preview the weekday request in India time. Clarify that you want **unsent enquiry drafts for review**. Check stipend, graduation, contact exclusions and the five-result cap before saving inactive. The default produces no scheduled run. A rehearsal uses recorded data. The [automation and worker notes](COMPLETION_STATUS.md) describe the limits.
6. Check deadlines, interview slots and reminders separately. Use local ICS only for a resolved time. Check Settings for held work and the activity trace. Missing coverage is unknown. A simulated acceptance does not establish delivery.
7. Pause a pending review or rule before edits. For an uncertain outcome stop, preserve the receipt and check the original source before any authorized reconciliation. Never send again to see if it worked. Sign out, close the original tab or wait for timeout. Wait for **Shutdown verified** and a zero exit. The demo discards its workspaces.

## Keep your own work

Only use [the personal installation procedure](PERSONAL_WORKSPACE.md) after a separate operator decision about the local database, access and backups. The disposable command cannot initialize that installation. A prepared personal workspace has one trusted OS user and no shared login. After setting the documented port and protected passfile path, run

~~~powershell
& .\.venv\Scripts\python.exe -B .\scripts\personal_workspace.py --run --port $port --passfile $passfile
if ($LASTEXITCODE) { throw 'Check the installation binding and schema before retrying.' }
~~~

The original tab controls shutdown. After restart check the profile revision, saved role and action history before continuing. For a new search with no provider, use a permitted manual listing or a small CSV in Companies and confirm the preview. Leave optional services off for normal offline use. The personal launcher never adopts an operator installation.

## Verify an installation

Windows verification used Python 3.11.8, PostgreSQL 17.12, Node 24.14.1, npm 11.11.0 and uv 0.12.19. Keep secrets, runtime configuration, browser profiles and model assets outside release files. No .env in the release root. Follow [the release prerequisites and untested Linux equivalents](R12D_RELEASE_READINESS.md). The supported release test uses the allowlisted Git index and an empty temporary directory, trusted local package caches, matching PostgreSQL tools and an installed Chromium. From the prepared repository run each command separately. Wait for each to exit.

~~~powershell
& .\.venv\Scripts\python.exe -B .\scripts\capability_status.py
if ($LASTEXITCODE) { throw 'Inventory mismatch' }
& .\.venv\Scripts\python.exe -B .\scripts\offline_quality.py --quick
if ($LASTEXITCODE) { throw 'Quick checks failed' }
& .\.venv\Scripts\python.exe -B .\scripts\offline_quality.py --full
if ($LASTEXITCODE) { throw 'Inspect the new private report' }
& .\.venv\Scripts\python.exe -B .\scripts\rehearse_student.py --verify
if ($LASTEXITCODE) { throw 'Check restore and shutdown' }
& .\.venv\Scripts\python.exe -B .\scripts\student_journey.py --rollback
if ($LASTEXITCODE) { throw 'Check disabled feature paths' }
& .\.venv\Scripts\python.exe -B .\scripts\release_rehearsal.py --stage
if ($LASTEXITCODE) { throw 'Clean installation failed' }
~~~

The release rehearsal verifies file hashes, installs offline from locks, builds assets, runs quick checks, serves the authenticated student bundle and exercises restore and shutdown. It removes the temporary release tree. A missing package, browser or server binary requires a reviewed cache or separate acquisition decision. Do not switch on network access to make the test green. Avoid reusing historical evidence locations for individual browser scripts. Run those through the full runner or give each invocation a fresh ignored directory with the supported CAREERPILOT_EVAL_RUN name.

## Restore and rollback

- Before any authorized upgrade, suspend triggers and dispatch, close the application and preserve the matching database, document directory and installation marker together. Record the current release manifest, schema heads and unresolved operation identifiers privately. Keep encrypted backups and protected credentials separate.
- Rehearse into a distinct clean target with no outgoing transport. Verify schema, counts, row hashes, sequence positions, document bytes, owner generation, immutable attachment references and held outcomes. Never attach the restored queue to operational providers for this test.
- A failed migration, attachment mismatch, permission mismatch or unexpected effect blocks cutover. Keep the failed target isolated. Restart the previous verified build only with its compatible data and original flags. Restore the matching complete pre-upgrade set on a separate approved target if the previous build cannot read the new schema. Avoid downgrading a populated database in place.
- Keep STOP active and unresolved actions held through restart or recovery. Check the durable operation ledger before any further decision. Regranting membership does not renew a previously revoked job. [Worker prerequisites](LOCAL_WORKBENCH.md) and [measurement limits](READ_PERFORMANCE.md) apply.
- COPY in the rehearsal proves consistency of the tested disposable data. It does not establish production backup retention, point-in-time restore, disaster recovery or hosted operational readiness. Neither pg_dump nor pg_restore was available for that proof.
