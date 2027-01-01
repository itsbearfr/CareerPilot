# Personal Aurora on one computer

## Windows daily use

For an existing installation in `D:\CareerPilot-Personal`, press **Start**, type **CareerPilot** and open the shortcut. Wait for the private browser to show the workspace. You do not need Codex, a terminal or a password. Access depends on your Windows account. Lock the computer when you step away.

1. In **Profile**, review résumé facts, preferences and the time zone. Only confirm information you can substantiate.
2. In **Companies**, paste a permitted listing or preview a CSV. Confirm the rows you want to keep. A new installation starts empty.
3. Use **Discover** to compare and save roles. Open **Résumé Studio** to select evidence and review drafts. The assistant can use local tools. Live model calls, automatic discovery, mail, calendar sync, submissions and schedules are off.
4. When you export a file, wait for the saved path. Open `D:\CareerPilot-Personal\exports` in File Explorer. The launcher creates this folder on the first successful export and keeps timestamped copies. Treat diagnostics, résumés and calendar files as private.
5. Save your edits and close the original tab. The web server and database stop. Saved records and documents remain. Start the app again to return. Sessions have an eight-hour limit. Unsaved forms and tab state can expire.

The shortcut starts the app only on request. It uses installed Python 3.11, Chrome or Edge, a dedicated virtual environment and the local PostgreSQL 17 runtime. Keep the installation folder in place and outside synced folders. Do not start a rehearsal or another instance on the same ports. If launch fails, check `state\status.txt` and look for an existing window. If a port is busy or a binding check fails, preserve the folder and investigate before restarting. Never delete a lock, a database file or an ownership marker to bypass an error.

### Local semantic matching and public projects

Open **Discover**, expand **Personalised search & match evidence**, enter preferred terms, select **minilm** under **retrieval** and choose **Check matches**. Use **hybrid** to combine keyword and semantic scores. Models run locally. For a one-time public README preview, use the [separate project preview command](LOCAL_INTEGRATIONS.md). The ordinary Start shortcut stays offline.

### Back up after making changes

Close the original tab and wait for `state\status.txt` to say the session closed. Run the following in PowerShell.

~~~powershell
& 'D:\CareerPilot-Personal\app\.venv\Scripts\python.exe' -E -s -B 'D:\CareerPilot-Personal\app\scripts\personal_desktop.py' backup
if ($LASTEXITCODE) { throw 'Backup failed. Preserve the installation and check the error.' }
~~~

The command creates and verifies a new ZIP in `D:\CareerPilot-Personal\backups`. It contains the stopped database, matching document tree and marker, local database credentials and any exported files. These archives are **unencrypted**. Keep them within protected storage. Do not attach them to bug reports or commit them. The initial backup covers only the new empty workspace. Backups are manual. A copy on the same drive does not protect against drive failure.

For recovery, preserve the original installation. Have an authorized operator extract a verified archive into a separate empty protected installation with the matching app and PostgreSQL version. Keep the original closed. Use the restored copy's launcher in `check` then `verify` mode and confirm records and files before choosing a replacement. Never run `setup` on an existing workspace. A ZIP integrity check alone cannot prove that recovery works.

## Separate operator-managed installation

The commands below describe an alternative installation with a separately managed database. The Windows shortcut above does not need these commands. Optional command-line features such as the extension, reranker and OCR require their own prerequisites.

Use this mode for one trusted local OS user with a separate local PostgreSQL installation. It saves changes. The disposable student rehearsal deletes its own data. Both run on 127.0.0.1 port 8022 and must not run together. For practice use the [disposable walkthrough](R12D_RELEASE_READINESS.md). Personal mode has no hosted sign-in, shared access, operator access, broker, outgoing transport or scheduler. It does not prove private pilot readiness.

## Preparation by the local operator

Use the reviewed release and Python 3.11 with the locked assistant dependencies, the production frontend build and an installed project Playwright Chromium. Keep the checkout free of operator configuration and .env files. Do not install new software or create a permanent installation without separate permission. This release was tested on Windows. The Python launcher uses portable paths but Linux was not exercised.

A separately authorized operator must prepare a dedicated PostgreSQL 17 database named careerpilot_personal on IPv4 loopback. The login and database owner must both be careerpilot_local. It must have no superuser, replication, role creation, database creation or row-security bypass privileges. Require the exact database comment careerpilot-personal-local-v1. Use an empty database with no unrelated schemas, objects or extensions. Do not reuse an operator, demo, pilot or shared database. Keep the OS account, installation directory, PostgreSQL passfile and backups private. Point the passfile only at this database, role and port. Do not paste its contents into a shell, chat, configuration file in Git or URL.

The launcher uses the existing private folder under the installation root and creates personal-v1 only during explicit preparation. Set $port to the assigned PostgreSQL port and $passfile to an absolute native path outside the release. Use the actual terminal variables in Windows PowerShell 5.1. The preparation command creates the ownership marker, private document tree and five schema heads. It must only be used on an approved target.

~~~powershell
& .\.venv\Scripts\python.exe -B .\scripts\personal_workspace.py --prepare --port $port --passfile $passfile
if ($LASTEXITCODE) { throw 'Preparation stopped. Check the database and folder binding.' }
& .\.venv\Scripts\python.exe -B .\scripts\personal_workspace.py --check --port $port --passfile $passfile
if ($LASTEXITCODE) { throw 'Check the installation before launching.' }
~~~

The check expects the ownership marker, document directory, five schema heads and frontend entry point. No login, URL or provider credentials are printed. A missing passfile, wrong role, conflicting directory, occupied application port, stale schema or a second active host must stop startup. Close the other local application first. Keep the existing folder for recovery. Never point this command at someone else's installation.

## Operator-managed daily launch

~~~powershell
& .\.venv\Scripts\python.exe -B .\scripts\personal_workspace.py --run --port $port --passfile $passfile
~~~

A new private browser opens with an eight-hour local session. The local launcher grants access to the user who can open the protected installation and database. There is no new account password. Check Settings for the personal workspace label. Close the original tab to end the session and stop the server. The personal database and documents remain. Run the same command to return. Changing the browser profile does not transfer access.

Start with Profile. Confirm facts after reviewing the original résumé, choose preferences and check the time zone. Use Companies to preview permitted manual or CSV listings. Confirm only the desired batch, open Discover, save roles and ask for a comparison. Check the evidence and review each draft. Capturing a listing or keeping a draft never submits an application. Monitor Workspace health in Settings. Keep uncertain actions held and inspect receipts. Use the individual pause control for local drafts. No background campaign or delivery is running.

## Recovery and updates

Close the original tab and wait for shutdown before maintenance. Preserve the entire personal-v1 directory including the hidden marker and the matching database as one private backup set. Use an approved PostgreSQL backup tool with a separate restore target. Verify both before upgrading. Do not copy credentials into the release or point a restored instance at an operational queue. There is no automated production restore or data adoption in this launcher. Backup freshness remains unknown. Normal startup checks heads and never applies a migration. If setup was interrupted before commit, an approved preparation retry can reuse only the matching empty document structure. An existing completed installation must pass all binding checks. A mismatch requires recovery from the corresponding backup set. Do not delete markers or replace a populated database. Rolling back the executable leaves the new installation offline. The old operator and demo entry points cannot adopt it.

To verify the implementation without touching permanent data, run the following isolated test with the same frontend and disposable PostgreSQL 17 prerequisites as student rehearsal.

~~~powershell
& .\.venv\Scripts\python.exe -B .\scripts\verify_personal.py
~~~

It creates a synthetic temporary role and database in its own disposable server, proves atomic migration recovery and reopens the application twice with a new session and SQLAlchemy engine. The database server remains running between application launches. It removes its test installation at exit. The test does not initialize the operator's personal directory or contact a provider.

## Recognize a scanned page on Windows

Optional English OCR uses Windows PowerShell 5.1 and the already installed Windows en-US OCR engine. Add `--ocr` to the personal `--run` command to offer it for this session. Under Résumé Studio, inspect a PDF, then choose **Recognize this scan locally**. This step reads one English scan only. It requires one full-page JPEG without text, annotations or overlays, up to 2,400 pixels per side and four million pixels. Unsupported, encrypted or multi-page scans need manual entry. Do not change execution policy or install language packs to enable the button.

Check each proposed fact against the original. The engine can confuse I and l. The original and the resulting private source text stay in the workspace. Use the existing review form to correct individual facts. OCR cannot make a scan the approved base. Relaunch without the flag to stop new recognition. Stored excerpts remain available in the library. There is no provider connection, automatic profile update or schema change.

On a Windows machine meeting those prerequisites, run `& .\.venv\Scripts\python.exe -B .\scripts\verify_personal.py --ocr` to verify the real OCR path with a disposable synthetic PDF. The normal offline suite checks scanner boundaries without requiring a Windows language pack.
