# Aurora local user guide

## Run this Windows worktree

Use the existing locked Python 3.11 environment and Node 24. The following starts the **local connected** interface on an empty disposable profile database. Use only synthetic inputs. This machine rejected a bind to port 55436 during the review. The ignored preview helper uses a temporary PostgreSQL 17.12 cluster on 127.0.0.1 port 45436, a fresh credential and the same database owner and purpose checks. It does not use an operator database or install a service.

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2'
Push-Location frontend
npm run build
Pop-Location
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
& .\.venv\Scripts\python.exe .\private\phase3-final\preview.py
```

Leave the first window running. In another PowerShell window run

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2'
Invoke-Item -LiteralPath '.\private\profile-demo\OPEN.html'
```

Follow the private link in that file. After sign-in, visit [Aurora](http://127.0.0.1:8017/v2/) in the same browser. Check for Local. Keep the launcher private. Ctrl+C in the first window stops this preview and discards the temporary database. The preview helper and downloaded test runtime are machine-local and excluded from Git. Files selected for upload may remain in private storage. Never use personal documents for this exercise.

## Other checkouts

For a clean V2 checkout use the [standard disposable service and database marker](REGRESSION_BASELINE.md) on its dedicated port. Set TEST_DATABASE_URL for that database in the same shell. Use a fresh empty marked database for initialization. No operator .env file. With the locked Python environment already provisioned, run

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2'
Push-Location frontend
npm ci --ignore-scripts --no-audit --no-fund
npm run build
Pop-Location
& .\.venv\Scripts\python.exe .\scripts\profiles_demo.py --initialize-disposable --serve --aurora-connected
```

For an already initialized disposable database omit --initialize-disposable. Use the same private sign-in and /v2/ path. This host deliberately opens with no opportunities. It does not import or seed the 500 test listings. An already provisioned local MVP simulation with a captured catalogue has the separate launcher described in [Phase 3B](PHASE_3B_REPORT.md). That configuration was not used for the connected browser runs.

For a separate **demonstration** of the sample catalogue, run the following after building. The Demo label denotes synthetic records and in-memory changes.

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2\frontend'
npm run preview -- --host 127.0.0.1 --port 4185 --strictPort
```

Open [Demo](http://127.0.0.1:4185/v2/). Demo bookmarks and conversations reset on reload. For access to the original connected workflow, open [the original host](http://127.0.0.1:8017/) after launching the profile host. To roll back the UI, stop the test host and run the original initialized disposable launcher without either Aurora option. There is no migration to reverse. Do not discard a database containing work you want to retain.

## Manual acceptance

1. Check Local, open My profile and start blank or upload a synthetic text PDF or DOCX. Inspect the extracted text. Confirm one supported proposal and reject another. Set preferences and windows, then finish. Confirm that the dashboard follows the configured timezone.
2. On a host with disposable listings, open Discover. Search, filter, switch cards and list, compare two to four roles and inspect unknown eligibility. Save a search and a bookmark. Reload and verify Saved. On the empty host check the empty state instead.
3. Open a listing and use Ask about this opportunity. Inspect a draft and its unverified recipient. Switch the dock to full view, rename, create a thread and restore an earlier one. Remove context. Check that sending remains unavailable. Alt+J opens the local assistant, Ctrl+K or Command+K opens search and slash focuses the dashboard command.
4. Inspect a disposable assisted case. Without an existing eligible submitted record, a stage change must be unavailable. For an eligible fixture, open the form by keyboard or drop, enter a note, review, confirm and inspect the timeline. Never invent a receipt or resubmit a held case.
5. Add a local interview. Compare the device-time entry with the workspace-time preview, month view, agenda and summary. Review approvals separately. Verify that Settings describes the disconnected integrations and links to original controls.
6. Change a profile fact, explicitly review the proposal and compare a prior revision. Confirm restore only in the disposable workspace. Check that the old history remains and a new revision appears.
7. Check narrow layout, keyboard return focus, system motion and both themes. In an isolated test session, clear its site cookie and refresh. Sign in via the private file. On a failed write check the actual record before any further change. Do not use live credentials or authorize an external action.

### Discover employer boards

On the connected workbench, open **Discover → Sources** to inspect available boards, eligibility, last attempt, last full check and the next permitted refresh. Choose a board and press **Refresh now**. Use **Cancel refresh** to discard a pending result. Saved roles can retain historical information after closure. Open **Watched vacancies** for recent local notices and **Watchlist and source review** for company watches or reviewed imports. No page visit requests a board. **Recorded · offline** identifies synthetic observations. See the [local source setup](LOCAL_WORKBENCH.md) and [evidence matrix](R4A_DISCOVERY_REPORT.md).

## Reading a personal search sample

In the dedicated FreeHire India session, Discover opens Sources. **Refresh now** starts the one permitted check. Loading, viewing and saving never start another check. The status includes the policy attempt. A full page or a provider total can still describe a sample. The last full check only changes after complete coverage.

Compare valid rows with qualifying internships before applying additional Discover filters. Verify leads with the original employer independently. FreeHire links and tracking redirects are unavailable in this session. A failed or interrupted check can leave older records visible. Review freshness and stop if local evidence could not be saved. Close the private window when finished. The launcher discards the workspace.
