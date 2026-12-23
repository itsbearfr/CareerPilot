# R12D · Release readiness and recovery

## Decision

The supported scope is one supervised, disposable student demo with synthetic workspaces on loopback. Nothing in these checks authorizes a real account, standing discovery, external call, dispatch, submission, calendar write, scheduler or deployment.

| Category | Verdict and reason | Smallest remaining test and prerequisite | Rollback |
| --- | --- | --- | --- |
| Local student demo | Ready within the stated Windows scope. Local sign-in, two workspaces, connected browser and API journeys, independent restore and shutdown were exercised. | Repeat with another clean machine and comparable CPU load before extending support. | Close the demo tab or let the timer expire. |
| Private pilot | Blocked. Disposable issuer and data only. Repeatable reporting slowdowns under load remain open. | After a security and retention review, use a separate test identity provider on an approved secure origin and exercise two accounts, a slow request, removal, expiry and recovery. Profile analytics under fixed load. | Disable the test issuer and process mode. Revoke the pilot sessions and quarantine only the test workspace. |
| Independent infrastructure | Python process verified locally. Distributed delivery blocked. No Redis, Docker, n8n or container proof. | Reconcile worker pins and hashes first. With separate authority, exercise two isolated broker consumers, delayed replay, a crash after commit and membership removal. | Stop those consumers, isolate their namespace, retain holds and revert to the local transport. |
| Live providers | Blocked. No live result follows from synthetic recordings. | Verify one provider at a time using the prerequisites below. | Turn off that adapter and reconcile any uncertain effect manually. |
| Public deployment | Blocked. No production identity, network isolation, TLS, operational telemetry, restore objective or hosted CI proof. | After the previous gates pass and an independent security review, exercise a non-public staging restore, access review, monitoring alarm and rollback with synthetic data. | Withdraw staging ingress, stop workers and preserve the protected snapshot. |

## Windows PowerShell 5.1 runbook

Use a clean directory without an operator .env file. Prerequisites are Python 3.11 with locked assistant, intelligence and dev dependencies, uv, Node 22.12 or newer, the locked frontend install and production build, PostgreSQL 17 tools, the matching Playwright Chromium revision and a visible Chromium browser for the interactive window. This machine also had installed desktop Chrome. The optional local inference models, operator identity, broker and scheduler are unnecessary.

~~~powershell
Set-Location 'D:\CareerPilot-V2'
.\.venv\Scripts\python.exe -B scripts\rehearse_student.py --demo --seconds 5
.\.venv\Scripts\python.exe -B scripts\rehearse_student.py --verify
.\.venv\Scripts\python.exe -B scripts\offline_quality.py --quick
.\.venv\Scripts\python.exe -B scripts\offline_quality.py --full
.\.venv\Scripts\python.exe -B scripts\student_journey.py --rollback
~~~

Run one command at a time. The five-second demo exercises timed shutdown. Use 300 instead of 5 for an interactive visit, up to 600. Press **Sign in to the local demo** during the first two minutes and select **Study 1**. The visible demo starts empty. The verification mode supplies the synthetic history and checks both widths. A full evaluation takes substantially longer. Its report is private.

For shutdown close the tab in that dedicated browser or let its timer expire. The process waits for its own browser and loopback servers, stops its own temporary clusters and removes their directories. Wait for the shutdown confirmation and a zero exit code. Do not kill processes by name or delete a database by name. The rollback command rehearses feature disable and re-enable with preserved history. Also leave CAREERPILOT_STUDENT_LAB unset or zero and CAREERPILOT_LOCAL_JOBS disabled on ordinary hosts. Do not connect a member job to the operator consumer. Existing legacy launchers, assistant permissions and manual review paths remain separate.

If port 8022, 45530, 45531 or 45534 is in use, wait for that test to finish. The regression cluster needs 55436. For missing executables, check the installed PostgreSQL 17 bin directory, uv, Python and npm on PATH. For a browser mismatch, verify the installed revision under private/phase5/browsers or supply a trusted absolute PLAYWRIGHT_BROWSERS_PATH to the student launcher. Rebuild frontend/dist with the locked frontend installation if the shell is absent. If either package cache is incomplete stop that install and identify the missing lock entry. Do not turn on downloads, substitute another student's directory or point a test at an existing database.

Linux equivalents below are untested. They require the same offline prerequisites, PostgreSQL 17 on PATH, a matching browser and a display for the visible demo.

~~~sh
.venv/bin/python -B scripts/rehearse_student.py --demo --seconds 300
.venv/bin/python -B scripts/rehearse_student.py --verify
.venv/bin/python -B scripts/offline_quality.py --full
.venv/bin/python -B scripts/student_journey.py --rollback
~~~

## Clean release boundary

From the reviewed index run the following command. The default without --stage only verifies local release hashes.

~~~powershell
.\.venv\Scripts\python.exe -B scripts\release_rehearsal.py --stage
~~~

Only approved regular Git blobs matching the allowlist and manifest enter a new temporary directory outside the checkout. The manifest accompanies the hashed files. No history, audit originals, user configuration, credentials, private evidence, caches, dependencies, browser binaries or model weights are copied into the candidate. The rehearsal checks a fresh frozen offline uv environment with copy mode, offline npm ci with lifecycle scripts disabled, production build, quick evaluation, connected student check, restore and shutdown. Installed browser and PostgreSQL executables are external prerequisites. Tool caches are explicit installation inputs. The temporary install and tree are discarded. Publication, links and the exact candidate hashes are checked separately at the staged boundary. No archive or remote operation is needed.

## What was verified

* Startup used R11C 6f2af4ef7f3b77c25ba64b53d9361c299b64ccda and 707 release hashes. The access checkpoint had 711, worker 716 and evaluation 721. The current candidate has 725 plus the manifest. The 18 original audits remain private and untracked. The 26 protected baseline hashes match. A spent source receipt stays spent and Enterpret stays pending.
* The [identity check](R12A_IDENTITY_AND_WORKSPACES.md) covers separate browser contexts, shared access, partial setup, rotation, revocation, expiry and switching. The [worker proof](R12B_WORKER_AUTHORIZATION.md) covers independent Python, leases, replay, recovery and membership fencing. The [quality report](R12C_EVALUATION_AND_CI.md) includes denominators, unavailable models and sample-by-sample performance ranges. Comprehensive checks ran after the last application change. Subsequent launcher, evidence collection and release checks were exercised separately.
* The R1 probes retained the conflict and unpaid exclusions, selected-role CV context, search parity and draft totals. The workspace and profile tests cover empty setup, representative legacy migration, interrupted and repeated backfill, two writers and rollback. Recorded ingestion, independent readers and source boundaries passed. The 19-listing ranking fixture gave 4 matches, 7 reviews and 8 exclusions with zero promoted conflicts.
* All 50 assistant cases used deterministic or simulated proposals. The R7 fake-only sink exercised uncertain holds and reconciliation. R8 verified export content, approved CV v2 bytes and historical attachment continuity. The R10 fixture had 12 rows, 11 distinct roles, seven qualifying firms and five unsent reviews ordered silver, hazel, cedar, quartz, pine. Optional capture and referral checks remained compatibility tests.
* R10 interview preparation reached the R11 pack service and weekly analytics generated the private review. Both rejected duplicate effects on replay. An unlinked interview requires a conscious document choice or limited practice. A reschedule moved one interview from 11 January 2027 at 16:00 to 12 January at 01:30 in India. Five original recorded enquiries, two follow-ups and two responding threads yielded 40% and a 12-hour median. A separate period check yielded 99 hours. The conversation fixture had zero supported submissions.
* The integrated check signed in through real local browser controls at 1440 dark and 390 light. It used those sessions through the application API for onboarding, stored-catalogue conversation, CV creation and manual draft review. Recorded events were then loaded in each browser for calendar, document inspection, practice and analytics. Keyboard, scoped axe checks and overflow checks ran. This is a mixed browser and API journey. It does not automate every click or establish broad assistive-technology coverage. Initial fixture failures exposed the additional generated PDF and an already-loaded dashboard after out-of-band writes. The fixture now asserts third-document identity alongside the approved second version and reloads after inserting recorded activity.
* The full command retained all 2,291 R11C identities and markers and passed 2,302 Python tests, 15 frontend tests and 15 Playwright scenarios. Frontend build, lint and type checks passed. The 82 affected checks at this checkpoint are a subset. Eight historical Python formatting findings and the existing Starlette warning remain. Application and guarded browser observations showed zero external attempts. No external service was activated.

## Restore and operational limits

The local PostgreSQL bundle lacks pg_dump and pg_restore. The rehearsal instead verifies each disposable cluster's data directory, loopback address, database, ownership and purpose. It snapshots table contents with PostgreSQL COPY under repeatable read, including sequence state. A separate empty cluster gets its own locked migrations, followed by transactional data import, seed checks and a document-tree copy. No live jobs run on the restored target. Canonical row hashes and relative document hashes match across 42 tables and seven files. This includes IDs, approval records, membership generation, the saved attachment and a synthetic unresolved job. The job still requires reconciliation. A private sentinel in its payload was excluded from public job results, readiness, reports and the rendered page. The session directory is deliberately ephemeral. A production restore would also need encrypted backup storage, access review, independent keys, point-in-time recovery and a measured recovery objective.

The base and intelligence lock pins match the common uv entries. The optional workbench lock lacks hashes and differs from uv for idna (3.22 versus 3.20), PyYAML (6.0.5 versus 6.0.4) and urllib3 (2.8.1 versus 2.8.0). Resolve and hash that dependency set before an image test. Static inspection covered four Dockerfiles and compose definitions. The local worker profile has an internal Redis network and no scheduler. Its image copies only backend code and dependency locks. Other compose definitions include operational services and must remain off. The build context explicitly excludes audit originals. No image build, broker service, container isolation, hosted workflow or n8n execution was tested.

| External capability | Required isolated proof after separate approval | Fallback |
| --- | --- | --- |
| Real identity provider | Verify issuer, audience, callback state, revocation and recovery with disposable accounts | Local fixture only |
| Redis and Docker | Resolve locks, prove worker network boundaries, broker loss and held replay | Local database consumer |
| n8n | Inspect a signed disposable event, duplicate suppression and independent STOP control | Keep all five exports inactive |
| Real model inference | Obtain authorized local assets, hash them and repeat factuality, privacy and fallback cases | Lexical tools and reviewed drafts |
| Gmail | Use a separate test mailbox and verify acceptance, monitoring, uncertainty and reconciliation | Disable transport and retain holds |
| Google Calendar | Use a sandbox calendar to verify scope, reschedule, conflict and rollback | Manual ICS export |
| Standing discovery | Require a new source-specific grant and verify limits, freshness and shutdown independently | Recorded catalogue and manual imports |
| Deployment | Independent secure ingress, authorization, backup and rollback rehearsal | Keep the candidate local |

## Capability comparison

The [versioned matrix](../../evaluation/capabilities_r12.json) maps all 89 original requirement IDs to 182 distinct capability IDs with owner, historical classification, present evidence scope, limits and next tests. Its evidence paths are suite references at the stated scope. A guarded boundary or unavailable service is not evidence of live behavior. There are 57 offline verified, 83 partial, 19 simulated, 9 missing, 8 externally unverified, 4 disabled and 2 configuration-required entries. No original audit is needed to consume it. Phase 0 had 1,733 passing tests and the earlier audit included broken query, selection and counting cases. R12 retains the regression identities and adds local identity, revocable process work and restore evidence. Changes in test counts do not measure product completion.

The next most useful check is an isolated two-account identity-provider callback and revocation rehearsal on an approved secure test origin. Keep every operational integration disabled.
