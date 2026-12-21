# R4A · Manual employer board discovery in Aurora

**Local verification only.** Connected Vue, FastAPI and PostgreSQL, with synthetic HTTP responses for every provider and policy read. Real board availability, current terms, permissions and live rendering remain unverified. No account connection, outreach, application, inference, recurring task, deployment or remote Git action.

## Try it in Windows PowerShell

The existing Python 3.11 environment, locked frontend dependencies and private PostgreSQL runtime are prerequisites. Start from a clean local environment without an operator .env file.

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2'
$env:npm_config_offline = 'true'
Push-Location frontend
try {
    & npm.cmd run build
    if ($LASTEXITCODE) { throw 'Build failed' }
} finally { Pop-Location }
& .\.venv\Scripts\python.exe scripts\workbench_demo.py --recorded-boards
```

Open the printed private OPEN.html, sign in once and open http://127.0.0.1:8017/v2/#/discover. In Sources, watch **CareerPilot Synthetic Demo** under Watchlist and source review. Select its Greenhouse board and press **Refresh now**. Check coverage, times and watched vacancies. Search for **Software Engineering**, ask the assistant for Python internships, save a result and reload. Repeat after cooldown. The timestamp advances without a second notice. See [setup and recovery](LOCAL_WORKBENCH.md) and [route contracts](API_CONTRACTS.md). Use Ctrl+C to stop and discard the disposable demonstration. The normal launcher leaves board reads off.

## What changed

The verified junction on branch `careerpilot-v2` started at R3 `533a7663e1d59c5366fa0d97af70f45ff28ab65f` with parent R2B `d5dddc5cf1cfa8c16b7756674d440ca3a63b586f`. No tracked or staged edits at preflight. The 18 untracked audit documents were inventoried by path and SHA-256 privately. No other worktree was used.

* The service API already exposed a credential-protected discovery route, registry and run ledger. The product dashboard also had `POST /api/product/discover`, with a verified-profile gate, a separate 15-minute cooldown, an in-memory catalogue and a private JSON overlay. Neither route gave a scoped Aurora user a selectable board. The new opt-in host excludes that legacy overlay and the production/campaign modes. No service key enters the client. Legacy operator and default connected modes remain available.
* The authenticated Aurora mutation resolves a server-known source inside the R2A dashboard. Its user, engine, planning store and private document root are bound together. The workspace host verifies the session, scope and current membership. Source ID and operation UUID are the only accepted fields. No browser-supplied URL, credentials or query reach an employer. A company watch alone has no retrieval authority.
* An existing planning advisory lock serializes the short reservation. Database rows keyed by board and operation bind the owner namespace, configuration, cooldown and random fence. Replay returns the prior result without another GET. The existing transaction-scoped R3 claim serializes ingestion across workers. Its transaction still spans the bounded provider call. There is no planning lock during network waits, retry loop or worker schedule. Membership and lease checks run before reads and during finalization. A cancelled, superseded or expired result cannot commit. On interruption the busy lease expires after the source limit plus 15 seconds. A new deliberate UUID is required.
* The standing public GET path builds allowlisted URLs, checks robots policy, enforces host spacing, blocks access denials and retains a private journal. Live transport uses the existing pinned HTTPS boundary. The recorded transport substitutes synthetic HTTP responses before network I/O while exercising real URL builders, policy and parsers. Journals, stored jobs, configuration and run mode retain fixture provenance. The adapter builder alone receives a temporary request-building configuration. Recorded links are inert in Aurora.
* The source budget caps provider pages at 1–5, page size at 100 where applicable, each GET at 10 seconds and 2 MiB, and total source time at 120 seconds or a lower configured limit. Policy GETs are separate from the provider page count and count against elapsed time and the standing host budget. Minimum host spacing is three seconds or a longer configured or robots interval. Offline checks simulate spacing. No redirects, authenticated reads or automatic retries. The board cooldown floor is 60 seconds. HTTP 429 defers to Retry-After with a one-year storage ceiling. Missing instructions use the floor. A public-policy denial needs manual review.
* The R3 writer, duplicate review, changes, notifications, per-source status and DiscoveryRun finish in one transaction. A short reservation survives a process loss. No schema change, separate job database or migration history. DiscoveryRun keeps provider evidence and the journal reference. Board planning rows track material fingerprints, aliases, visibility and freshness. Job content stays in the existing jobs table. The shared Aurora catalogue uses a repeatable-read snapshot for overview and search and feeds the existing R1 rules and assistant. The browser invalidates workspace data after completion, revalidates scope and polls only local status while busy or cooling. Bookmarks retain the original workspace key. Unlisted Ashby records leave public results without a fabricated closure.
* The first connected Greenhouse test failed with HTTP 404 on the absent Sources route at R3. It then passed through the real registry, writer and reader. A later regression test reproduced a closed role still counted as active. Active discovery now omits it and saved history survives reopening.

## Adapter evidence

| Source | Connected offline evidence | Limits |
| --- | --- | --- |
| Greenhouse | Exact policy and board GET with token and content flag, numeric post ID, sanitized HTML, optional dates, valid empty board, missing required fields and mismatched total. Changed deadline and stable first discovery on repeat. | Individual employer only. No closure on absence. Real host unverified. |
| Lever | Global and EU host and board identity, JSON skip/limit, repeated IDs, short final page, budget exhaustion, explicit closed and archived state, reopening and saved reference. | Duplicated or truncated pages keep incomplete coverage. An excluded record needs a matching hosted URL and ID for closure. |
| Ashby | Named board, compensation request, optional metadata and pay, listed-only results. A formerly visible posting with uncertain visibility is suppressed. | Denied board identifiers remain blocked. Unknown listing state does not establish closure. |
| FreeHire | Synthetic bounded search on the configured endpoint. A matching employer URL retains both source records and one notice. A different URL with the same company and title remains distinct. No tracking link fetched. | Personal-use discovery reference. Original employer verification remains necessary. Never a full snapshot. A valid elapsed closed_at timestamp can supply explicit evidence. No live aggregator configured here. |
| Tracker | Refusal before transport. | Written permission missing. No fetch or new permission. |
| Manual capture | Existing watch, preview and reviewed import routes and both operator journeys retained. | No network. Watches without vacancies remain valid. |

No provider grants broad company coverage. The recorded launcher offers only the three fixture boards already named by the registry. FreeHire was exercised through the isolated test registry. Live mode is unconfigured on the workbench.

## Counts, evidence and visibility

* Received counts raw provider rows. Skipped counts parser exclusions, including unlisted, invalid or duplicate rows where the adapter reports them. Inserted and existing count distinct repository identities written or re-observed. These can differ from raw rows. Identity includes provider, regional board, external ID and fixture status. First discovery is stable. Last observation, posting time and deadline stay separate.
* Changed and unchanged compare normalized content against the board observation index. Retrieval timestamps and volatile provider update stamps are excluded. A first observed identity starts history. Explicit closure and reopening have separate events. Omission, timeout, missing board, throttling and page truncation never imply closure. Only a complete check advances the last full success. A valid zero response is complete. Incomplete data may add positive evidence. A failed operation counts one failed attempt and retains earlier jobs.
* Only matching normalized company and canonical URL within the same fixture boundary share presentation and notification identity. Similar titles alone do not merge records. R3 retains manual-review and incomplete-coverage evidence. A watched, relevant new internship without an elapsed deadline generates a local notice. The durable deduplication set survives consumption, repeated refresh and restart. The recent list retains 200 entries and returns up to 30. This is a vacancy notice, with no claim of candidate eligibility. No location, pay, ranking or eligibility is inferred from board region or headquarters.
* Discover applies the existing server-side internship, preference, track, text and filter logic. The overview shows up to three active results and Discover returns pages of eight. The assistant uses the existing local planner and selection fingerprints. Failed and partial observations carry a stale warning. Check source status and remove restrictive search filters before concluding there are no vacancies.

## Verification

The existing baseline runner used clean, temporary PostgreSQL 17.12 clusters with loopback, data-directory, owner, database and disposable-marker checks. All sessions and identities were synthetic. The built Vue app ran on loopback with denied nonlocal browser routes. No real provider request, DNS validation or live permission check was made.

| Check | Result |
| --- | --- |
| Full Python run | 2,002 passed, zero failures, errors or skips in 882.53 seconds. One Starlette TestClient dependency deprecation warning. All 1,981 R3 collection entries and JUnit identities retained. The 21 additions are in test_r4a_boards.py. |
| Overlapping selections | 27 R1 correctness, 10 R2 ownership, 29 R2 recovery, 18 R3 ingestion and 21 R4A. These are already in the total. The integration, browser and database-fixture flags also overlap, with 435, 211 and 516 cases respectively. |
| Real route scenarios | Blank workspace, one watched vacancy and notice, dashboard count, search and chat key, bookmark, repeat, deadline change, zero, failed and mixed boards, regional pagination, aliases, closure and reopening. Independent clients, same-operation replay, second operation, busy, cooldown, cancel, interrupted lease, stale finish and configuration conflict. |
| Failure detail | Timeout, 429 and retry delay, malformed JSON, oversized response, malformed listing, total mismatch, redirect, robots denial and missing board. Disabled, denied and unknown sources made zero requests. |
| Frontend | Original 11 Vitest and 15 Playwright identities passed, including existing axe and layout checks. ESLint, Prettier, vue-tsc and production build passed. Scoped Ruff lint and format passed on all 14 Python files. |
| Other checks | Five R1 probes via four scripts. Authorization conflict and unpaid role excluded, draft count 0 → 1 → 0, strict search matched chat and the CV selected the second result. Both connected operator smokes, workspace isolation, delayed-response switch and revocation, legacy Node checks and recorded launcher initialization passed. |
| New connected browser evidence | Four additional journeys, 1440×980 and 390×844 in dark and light. Each exercised keyboard expansion, tab to selector, deliberate refresh, live status, saved reload, delayed read and failed refresh with prior results. Axe scanned the Sources panel in three states per journey. One journey also used the real assistant dialog. Synthetic full-page images for sources, success, saved and failure are ignored under `private/v2-r4a/screens` (16 files). Accessibility evidence is automated and does not include human screen-reader testing. |
| Isolation and restart | R2A member workspaces used the same board and separate databases and private roots. Empty peer, distinct watches, histories, notices, saved rows, a revoked membership and zero extra GETs verified. A new Python process opened the original disposable database, recovered all four bookmarks and notices, then repeated a listing without alerting. |

### Performance

Reproduction after the build with unused output labels and free loopback ports, from the repository root in PowerShell

```powershell
& .\.venv\Scripts\python.exe scripts\benchmark_ingestion.py r4arepeat --runs 3
& .\.venv\Scripts\python.exe scripts\benchmark_ingestion_readers.py r4arepeat
& .\.venv\Scripts\python.exe scripts\board_smoke.py
```

**R3 core control.** Three measured trials per size and case. The same fixed inputs, persisted jobs, run and response hashes and statement counts matched all 27 original R3 samples. Batches remain 256. Times below are seconds. RSS is the largest sampled Python working set in MiB, excluding PostgreSQL and the browser. Sampling can miss short-lived peaks. No time threshold is a pass condition.

| Rows | Initial median / SQL | Mixed median / SQL | R3 repeat median | R4A repeat median (range) | Repeat SQL | Peak / largest rise |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 0.093 / 6 | 0.081 / 7 | 0.146 | 0.113 (0.091–0.118) | 8 | 134.6 / 0.9 |
| 5,000 | 0.863 / 42 | 0.853 / 47 | 1.168 | 1.167 (1.146–1.231) | 62 | 131.6 / 2.7 |
| 10,000 | 1.767 / 82 | 1.613 / 92 | 2.146 | 2.062 (2.000–2.761) | 122 | 139.9 / 2.5 |

At 10,000 rows the initial and mixed medians increased from 1.687 and 1.580 seconds respectively. The repeat median fell by about 4%. Some trials overlapped separate test processes. These differences do not establish a causal change.

**Reader control.** The 57 R3 reader and dense-review measurements matched available signatures and SQL counts. The original R3 reader harness uses its preloaded catalogue with board access off. Four concurrent routed overview reads overlap a 256-record writer held before commit. They see committed state and complete before the writer is released. The harness reports wall time for that group, with no group SQL or RSS attribution. Single overview and search still use four and three calls.

| Rows | Overview / search median | R3 four-reader median | R4A four-reader median (range) |
| ---: | ---: | ---: | ---: |
| 500 | 0.042 / 0.034 | 0.080 | 0.131 (0.127–0.233) |
| 5,000 | 0.207 / 0.210 | 0.521 | 0.956 (0.897–0.962) |
| 10,000 | 0.431 / 0.406 | 0.981 | 1.825 (1.770–2.087) |

The initial run showed slower readers. At 10,000 the overview peaked at 179.5 MiB and search at 179.6 MiB. Direct keyword and BM25 medians rose from 0.455 and 0.413 to 0.782 and 0.854 seconds. Their combined maximum sampled process RSS was 185.7 MiB. The dense 500 control took 0.130 seconds median with seven calls.


A separate repeat with `scripts/benchmark_ingestion_readers.py r4asolo --sizes 10000` after the suite and other local workloads stopped measured four readers at **1.423 seconds** median (1.304–1.477), still about 45% above the R3 median. Overview took 0.351 seconds, search 0.343, keyword 0.548 and BM25 0.749. The R3 control does not invoke the new board projection. The slowdown remains a measurement to investigate on matched hardware and load. No provider benchmark or speed guarantee is implied.

**Connected board work.** Separate single observations from the instrumented HTTP route on a watched company. One compact synthetic Greenhouse listing was followed by 500, 5,000 and 10,000, each size repeated. One company, short content and different review cardinality make these SQL totals distinct from the many-company R3 control. No Internet latency. GET includes policy, local journal, simulated spacing, HTTP construction and parsing. Parse is a subset of GET. Observation includes material comparison and in-memory notice staging. Transaction serialization, duplicate review, membership checks, writes and response handling contribute to total wall time. The final column is a separate authenticated database-backed overview, always six SQL calls.

| Rows | New notices | Total s / SQL | GET s (parse) | Upsert s | Observe s | Peak / rise MiB | Overview s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 0.117 / 21 | 0.067 (<0.001) | 0.007 | <0.001 | 150.8 / 0.1 | 0.032 |
| 500 | 499 | 0.248 / 22 | 0.040 (0.008) | 0.085 | 0.052 | 152.2 / 1.3 | 0.074 |
| 500 repeat | 0 | 0.251 / 23 | 0.039 (0.006) | 0.105 | 0.034 | 152.9 / 0.7 | 0.056 |
| 5,000 | 4,500 | 1.719 / 41 | 0.189 (0.081) | 0.894 | 0.465 | 169.4 / 16.5 | 0.525 |
| 5,000 repeat | 0 | 2.223 / 59 | 0.220 (0.073) | 1.286 | 0.381 | 177.0 / 9.0 | 0.466 |
| 10,000 | 5,000 | 3.830 / 79 | 0.316 (0.143) | 2.144 | 0.950 | 195.6 / 22.9 | 1.080 |
| 10,000 repeat | 0 | 3.527 / 99 | 0.461 (0.232) | 1.855 | 0.764 | 204.7 / 17.6 | 1.096 |

Each input adds normalization, identity and fingerprint work. Watches use a dictionary and notice deduplication uses a set. The index and sorted notification identities are serialized in bulk. No per-vacancy evidence or alert SQL. R3 still writes last-seen data. Overview streams jobs in chunks of 256 but assembles eligible board rows in memory before server filtering and paging. Its 10,000-row peak reached 206.7 MiB. Large-history projection, growing observation and operation records, and the transaction held through a bounded provider read remain scaling constraints. Consider indexed projection and a retention policy before broad coverage. The current change does not introduce a new scoring model or recurring execution.

The four small Chromium measurements took 0.266, 0.279, 0.247 and 0.257 seconds from keyboard refresh to visible save control, including route and rendering time. These are single desktop dark, desktop light, mobile dark and mobile light samples, respectively. They are not a provider latency claim.

## Recovery and rollback

Inspect status before repeating any interrupted operation. A stale session requires a fresh authenticated document. Never paste a session link into reports. Keep an earlier result marked stale until rechecked. A completed zero check records zero received and no closure. Explicit close and reopen retain the underlying job and saved references. Recover a blocked board only after independent policy review.

Disable the optional board host or omit the recorded flag on the next authorized launch. For a code rollback, revert this single checkpoint in a reviewed maintenance window and rebuild the matching frontend. No down migration is needed. Earlier code ignores the extra planning entries. Retain the database, journals and bookmarks for history. The operator-only overlay remains separate. A fresh disposable demo discards its temporary database when it exits.

## R4B approval draft only

**No eligible employer board today.** The checked product registry has no employer entry with the required permission reference. One possible future candidate is the existing `product-enterpret` Greenhouse board `enterpret`, with recorded provenance at https://job-boards.greenhouse.io/enterpret/jobs/7723230003. A legacy live flag and standing public-read controls do not authorize this workbench. First verify the applicable personal public-board read policy and supply a reviewed board-specific permission reference and separate explicit R4B approval. No configuration was enabled.

If those prerequisites are satisfied, the proposed one-time check would allow just one GET to `https://boards-api.greenhouse.io/robots.txt` and, only if allowed, one GET to `https://boards-api.greenhouse.io/v1/boards/enterpret/jobs?content=true`. Respect any longer robots delay. Minimum spacing three seconds, 10 seconds and 2,097,152 bytes maximum per response, 60 seconds elapsed total, no redirects, retries, other hosts, login, tracking, cookies, personal payload or follow-on actions. Stop on denial, throttling, unexpected response or exhausted budget.

Use a newly verified disposable loopback workspace and empty temporary document root. Record only policy decision, status, times, sizes, digests, reported versus received totals, parser coverage, run mode and scoped Aurora counts. Do not presume any vacancies. Remove that isolated cluster, sessions, temporary journals and captured content after checking cleanup. Keep only approved redacted evidence. This draft has not been sent or executed. R4B, schedules and R5 remain outside this checkpoint.

## Local checkpoint inventory

The change covers 28 reviewed files. The publication list and digest manifest cover 605 allowed paths. The audit-only check uses version label 2.0.5. Neither the screenshots nor the 18 unchanged, untracked audit files are release inputs. The immutable local commit can be located by subject `feat: connect manual employer board discovery to Aurora with workspace-bound refreshes` and its R3 parent.

- `RELEASE_MANIFEST.json`
- `backend/app/adapters/aggregators.py`
- `backend/app/adapters/board_refresh.py`
- `backend/app/adapters/public_boards.py`
- `backend/app/adapters/standing.py`
- `backend/app/browser/passive.py`
- `backend/app/dashboard/api.py`
- `backend/app/dashboard/aurora_assistant.py`
- `backend/app/dashboard/aurora_data.py`
- `backend/app/services/discovery.py`
- `backend/app/workbench/board_data.py`
- `backend/app/workbench/boards.py`
- `backend/tests/test_r4a_boards.py`
- `config/publication_allowlist.json`
- `docs/v2/API_CONTRACTS.md`
- `docs/v2/FRONTEND_USER_GUIDE.md`
- `docs/v2/LOCAL_WORKBENCH.md`
- `docs/v2/PROGRESS.md`
- `docs/v2/R4A_DISCOVERY_REPORT.md`
- `frontend/src/api/local.ts`
- `frontend/src/features/opportunities/OpportunityCard.vue`
- `frontend/src/features/opportunities/SearchPage.vue`
- `frontend/src/features/workbench/BoardPanel.vue`
- `frontend/src/layouts/Panels.vue`
- `frontend/src/types/demo.ts`
- `frontend/src/types/local.ts`
- `scripts/board_smoke.py`
- `scripts/workbench_demo.py`
