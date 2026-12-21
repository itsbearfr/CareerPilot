# R3 · Discovery ingestion and result parity

Parent `d5dddc5cf1cfa8c16b7756674d440ca3a63b586f` on `careerpilot-v2`. The direct parents are R2A `9c1471686131d7ff30a6d2dc1006cd22ba5b7e93` and R1 `77190622952606eaaf1766f9741c4c461705ca6b`. This is a local, synthetic PostgreSQL measurement. Retrieval, provider credentials, paid inference, background activation and real applications were excluded.

## Paths and ownership

* `backend/app/main.py::create_app` binds the service's configured engine and session factory to authorized discovery, paged jobs and run-evidence APIs. The board comes from the configured source. `services/discovery.py::discover` opens one transaction, claims the advisory lock for adapter, regional board and mode, checks the source cooldown when applicable, then calls the adapter. A `SourceError` still records failure evidence before rethrow. All write chunks, review queries and the success run commit or roll back together.
* `opportunities/identity.py::provider_key` and `uq_job_identity` use source, board, external ID and fixture flag. EU-prefixed boards remain distinct. URLs and legacy hashes remain references. First position and last payload win for repeated keys. Every submitted occurrence still participates in duplicate review. Updates preserve database ID and discovery time, replace nullable fields and write last-seen even on unchanged repeats.
* `adapters/standing.py::discover_product` also uses the two changed helpers on its existing session. Its source policy, prior snapshot read, relevance filter, absence evidence and transaction remain intact. That separate path does not call the discovery service's board claim. Its controls are covered by local tests, outside the timed workload.
* R2A binds one account and workspace pair to a dedicated database and document directory. The importer has a separately configured service identity and receives a prebound session factory. No browser selector chooses it. The lock, conflict target, candidate reads and run record use that same database. The guarded service API reads its own database. The workspace smoke and R3 test use fresh verified bindings. No new routing query appears inside ingestion.
* Aurora independently receives a host catalogue and projects private planning data. Workbench manual imports use their existing JSON state. No automatic feed from the job table into Aurora is claimed. This operation does not edit the planning row, document roots, aliases, bookmarks, evaluation history, approvals, reservations or execution holds. No new cache, schema, index, service or dependency.

## Cause and change

The R2B replay issued one attempted insert, one update and one duplicate SELECT per listing. The fixed operations were the source claim and discovery run insert. The first load skipped updates. The SQL counts reproduced the earlier audit exactly at all three scales.

`repositories/jobs.py` first deduplicates the entire response. Each group of up to 256 distinct keys goes through SQLAlchemy Core bulk insert with conflict handling and returned identity columns. At 15 fields per row this bounds a full insert at 3,840 binds and keeps the SQLAlchemy page below its default splitting threshold. Only keys absent from the return set enter an UPDATE joined to 14 parallel typed arrays using PostgreSQL `unnest`. The separate statement can see a competing committed insert at READ COMMITTED. No pre-read or PostgreSQL tuple metadata decides accounting. Pending ORM state is flushed first. When instances are retained, UPDATE RETURNING with populate-existing refreshes them in place. The normal empty identity map avoids fetching the payload back.

`adapters/duplicates.py` groups by source exclusion, fixture flag and the same lowercased input company. For at most 256 company keys per query, it filters first, partitions by database-lowercased company and numbers candidates by job ID. Each group returns at most 201 IDs and titles, at most 51,456 slim candidates per query. Candidate 201 triggers incomplete coverage and cannot become a match. The original title normalization and per-observation result order are preserved. The evidence still requires memory proportional to the number of actual matches. No automatic merging or execution clearance.

## Paired measurements

Windows, locked Python 3.11.8, SQLAlchemy 2.0.58 and psycopg 3.3.9, disposable PostgreSQL 17.12 on loopback. Each trial and size starts in a new marked database with an explicit owner before migration. The original process loaded R2B before runtime edits and stayed on those modules for its three repetitions. Separate processes loaded R3. Each case measures the real `discover` call through transaction commit. No ingestion warm-up. Connection creation, migrations, fixture construction, input hashing, post-commit validation and reporting are outside the clock. SQL counter callbacks and 20 ms RSS sampling run in both measurements. The counters capture statement shapes and submission counts, never bind values.

The fixed public baseline fixture supplies the clock, content and board. Initial and repeat batches have unique companies and IDs. The mixed case follows the repeat with half changed existing identities, one quarter new and one quarter repeated earlier identities, later timestamps, nullable fields and explicit partial evidence. The first two cases produce N inserted and N updated respectively. Mixed produces N/4 inserted and N/2 updated on N received. The dense control repeats 500 inputs for one company with 500 other-provider candidates, a separate warm-up and 5,500 ordered evidence entries. All runs use the same local adapter and service. No network retrieval.

The paired checks compare input digests, complete ordered job columns including generated IDs, response counts and persisted source, mode, status, errors, counts, evidence and ordered review lists. Only random run IDs and wall-clock run bounds are excluded. A lookup by each actual run ID checks existence and timestamp order. The harness separately verifies input immutability. Raw measurements stay private.

## Ingestion results

Every row below has three independent core samples per version. The dense control has three warm repeats in its own cluster. Times are seconds. Medians are calculated before rounding. The 10,000 unchanged replay dropped from 30,002 to 122 statements, a 99.59% reduction. All input, job, response and evidence comparisons agreed across all three pairs at every size. No percentile or live throughput estimate follows from three observations.

| Listings | Case | R2B seconds | R3 seconds | R2B median (range) | R3 median (range) | Speedup |
| ---: | --- | --- | --- | --- | --- | ---: |
| 500 | initial | 1.190, 1.421, 2.162 | 0.178, 0.103, 0.081 | 1.421 (1.190–2.162) | 0.103 (0.081–0.178) | 13.77× |
| 500 | repeat | 2.119, 2.463, 2.503 | 0.161, 0.121, 0.146 | 2.463 (2.119–2.503) | 0.146 (0.121–0.161) | 16.82× |
| 500 | mixed | 1.215, 1.849, 2.010 | 0.116, 0.085, 0.061 | 1.849 (1.215–2.010) | 0.085 (0.061–0.116) | 21.69× |
| 5,000 | initial | 13.482, 18.994, 19.888 | 1.289, 0.854, 0.788 | 18.994 (13.482–19.888) | 0.854 (0.788–1.289) | 22.23× |
| 5,000 | repeat | 20.293, 30.325, 32.382 | 1.495, 1.168, 1.021 | 30.325 (20.293–32.382) | 1.168 (1.021–1.495) | 25.97× |
| 5,000 | mixed | 24.964, 31.238, 36.719 | 1.072, 0.861, 0.733 | 31.238 (24.964–36.719) | 0.861 (0.733–1.072) | 36.30× |
| 10,000 | initial | 40.499, 37.265, 63.207 | 1.691, 1.687, 1.635 | 40.499 (37.265–63.207) | 1.687 (1.635–1.691) | 24.01× |
| 10,000 | repeat | 76.435, 84.286, 98.577 | 2.180, 2.110, 2.146 | 84.286 (76.435–98.577) | 2.146 (2.110–2.180) | 39.27× |
| 10,000 | mixed | 48.154, 58.793, 87.104 | 1.580, 1.677, 1.533 | 58.793 (48.154–87.104) | 1.580 (1.533–1.677) | 37.22× |
| 500 | dense | 3.049, 2.539, 2.858 | 0.153, 0.142, 0.134 | 2.858 (2.539–3.049) | 0.142 (0.134–0.153) | 20.19× |

### SQL shape

I, U and R denote attempted insert, actual conflict update and review. Add one claim SELECT and one run INSERT to the three call counts. SQLAlchemy cursor events count executed statements, including each insertmanyvalues page. The executemany column counts events flagged by the driver, already included in calls. R2B used zero such events and one row or lookup per corresponding statement. Batch updates use array binds. Statement sizes are UTF-8 SQL text, excluding all parameter values, wire framing, transaction messages and results.

| Listings | Case | Calls R2B → R3 | R2B calls I / U / R | R3 calls I / U / R | R3 rows or lookup keys I / U / R | R3 executemany events | SQL text bytes R2B → R3 |
| ---: | --- | ---: | --- | --- | --- | ---: | ---: |
| 500 | initial | 1,002 → 6 | 500 / 0 / 500 | 2 / 0 / 2 | 500 / 0 / 500 | 2 | 596,869 → 273,329 |
| 500 | repeat | 1,502 → 8 | 500 / 500 / 500 | 2 / 2 / 2 | 500 / 500 / 500 | 2 | 965,369 → 275,859 |
| 500 | mixed | 1,127 → 7 | 375 / 250 / 500 | 2 / 1 / 2 | 375 / 250 / 500 | 2 | 689,119 → 209,094 |
| 5,000 | initial | 10,002 → 42 | 5000 / 0 / 5000 | 20 / 0 / 20 | 5000 / 0 / 5000 | 20 | 5,965,369 → 2,729,969 |
| 5,000 | repeat | 15,002 → 62 | 5000 / 5000 / 5000 | 20 / 20 / 20 | 5000 / 5000 / 5000 | 20 | 9,650,369 → 2,755,269 |
| 5,000 | mixed | 11,252 → 47 | 3750 / 2500 / 5000 | 15 / 10 / 20 | 3750 / 2500 / 5000 | 15 | 6,887,869 → 2,094,179 |
| 10,000 | initial | 20,002 → 82 | 10000 / 0 / 10000 | 40 / 0 / 40 | 10000 / 0 / 10000 | 40 | 11,930,369 → 5,460,912 |
| 10,000 | repeat | 30,002 → 122 | 10000 / 10000 / 10000 | 40 / 40 / 40 | 10000 / 10000 / 10000 | 40 | 19,300,369 → 5,511,512 |
| 10,000 | mixed | 22,502 → 92 | 7500 / 5000 / 10000 | 30 / 20 / 40 | 7500 / 5000 / 10000 | 30 | 13,775,369 → 4,188,432 |
| 500 | dense | 1,502 → 7 | 500 / 500 / 500 | 2 / 2 / 1 | 500 / 500 / 1 | 2 | 965,369 → 262,699 |

| Path | R2B largest SQL bytes | R3 largest SQL bytes | R2B max binds | R3 max binds |
| --- | ---: | ---: | ---: | ---: |
| claim | 51 | 51 | 1 | 1 |
| insert | 736 | 132,832 | 15 | 3,840 |
| update | 737 | 1,265 | 17 | 14 |
| review | 457 | 6,948 | 3 | 258 |
| run | 318 | 318 | 8 | 8 |

Within one scope the number of calls is two plus one insert per 256 unique identities or fraction, one update per chunk with any conflict, and one lookup per 256 distinct companies or fraction. Separate source and fixture groups have separate lookup batches. The mixed workload places the existing identities first. Interleaving them could require more update batches. The same number of existing rows must still be written. Live discovery adds its pre-existing cooldown query.

### Memory

Sampled Python process resident working set in MiB, including fixture allocations and interpreter memory. The increase within a call uses its own start as baseline. PostgreSQL and other processes are outside this measure. Sampling can miss short peaks, and memory retained across sizes affects the next measurement. A zero rise means no higher sample was seen. Median absolute peak for the largest repeat rose by 6.0 MiB. Its median within-call rise increased from 0.5 to 1.9 MiB. The larger insert text and in-memory batches trade some memory for fewer calls.

| Listings | Case | R2B peaks | R3 peaks | R2B median (range) | R3 median (range) | Median rise from start R2B → R3 |
| ---: | --- | --- | --- | --- | --- | ---: |
| 500 | initial | 90.0, 124.2, 131.6 | 93.4, 124.9, 136.4 | 124.2 (90.0–131.6) | 124.9 (93.4–136.4) | 0.0 → 1.0 |
| 500 | repeat | 92.7, 123.6, 130.9 | 94.4, 123.7, 134.5 | 123.6 (92.7–130.9) | 123.7 (94.4–134.5) | 0.0 → 0.2 |
| 500 | mixed | 92.9, 121.7, 130.9 | 94.8, 123.6, 133.5 | 121.7 (92.9–130.9) | 123.6 (94.8–133.5) | 0.0 → 0.0 |
| 5,000 | initial | 109.3, 119.4, 129.8 | 110.7, 121.6, 133.9 | 119.4 (109.3–129.8) | 121.6 (110.7–133.9) | 0.3 → 2.5 |
| 5,000 | repeat | 114.2, 119.5, 129.9 | 116.3, 121.4, 132.7 | 119.5 (114.2–129.9) | 121.4 (116.3–132.7) | 0.3 → 2.1 |
| 5,000 | mixed | 115.4, 119.5, 130.0 | 117.1, 121.5, 132.6 | 119.5 (115.4–130.0) | 121.5 (117.1–132.6) | 0.3 → 1.8 |
| 10,000 | initial | 124.9, 126.1, 128.8 | 126.9, 126.9, 131.2 | 126.1 (124.9–128.8) | 126.9 (126.9–131.2) | 0.6 → 2.4 |
| 10,000 | repeat | 134.2, 130.8, 129.5 | 134.9, 136.8, 138.2 | 130.8 (129.5–134.2) | 136.8 (134.9–138.2) | 0.5 → 1.9 |
| 10,000 | mixed | 136.0, 131.2, 131.8 | 137.0, 138.1, 138.2 | 131.8 (131.2–136.0) | 138.1 (137.0–138.2) | 0.6 → 2.1 |
| 500 | dense | 97.6, 101.4, 101.9 | 99.7, 103.1, 102.5 | 101.4 (97.6–101.9) | 102.5 (99.7–103.1) | 1.1 → 2.5 |

### Variation and follow-up

The first series ran on a shared machine with variable competing local test and build activity. The slowest baseline replay took 98.58 s and the fastest 76.43 s. Timings varied even with identical statement counts. The reference audit used fewer large samples. The measured paired baseline is the comparator here. A further sequential pair used copies of both original modules verified byte-for-byte against R2B and the current modules, in fresh processes and clusters with the identical harness. All nine cases retained their original output hashes and query counts. These single corroborating samples are separate from the medians above.

| Listings | Case | R2B seconds | R3 seconds | R2B → R3 peak MiB |
| ---: | --- | ---: | ---: | ---: |
| 500 | initial | 1.549 | 0.097 | 89.6 → 93.6 |
| 500 | repeat | 2.362 | 0.099 | 92.1 → 94.5 |
| 500 | mixed | 1.604 | 0.073 | 92.4 → 94.5 |
| 5,000 | initial | 14.895 | 0.971 | 108.6 → 111.0 |
| 5,000 | repeat | 24.061 | 0.825 | 112.8 → 116.6 |
| 5,000 | mixed | 31.963 | 0.949 | 115.1 → 118.1 |
| 10,000 | initial | 44.298 | 1.468 | 125.5 → 127.9 |
| 10,000 | repeat | 93.355 | 1.911 | 133.5 → 135.3 |
| 10,000 | mixed | 49.573 | 1.082 | 135.5 → 136.0 |

## Reader checks

A separate TestClient calls the real R2A WorkspaceHost with an opaque synthetic membership. The session endpoint includes routing, ASGI and client overhead. The overview and Python search use a synthetic high-cardinality catalogue with the fixture marker cleared only in the host projection. Direct keyword and BM25 use the same fixed time, backend role and Python preference. SQL count is per measured request. Ranking signatures agree. No ingestion ran during the single-reader timings, although other local checks could overlap in separate processes.

For `four`, a real writer replays 256 listings with changed titles and holds its transaction immediately before commit. Another session sees the prior title, four simultaneous routed overview requests complete and a subsequent session sees the committed change. The interval includes pool startup and four completions. It excludes the writer and title probes. No shared SQL total was attributed to those overlapping readers. The writer barrier deliberately tests transaction overlap rather than simultaneous saturation of CPU and storage.

One warm-up and three samples per operation and size. Times below are milliseconds. The original two series ran under different background load. The long 5,000-record R3 observations also occurred for pure in-memory ranking, which never invokes the changed modules. Both paths were measured again sequentially to separate this variation from ingestion.

| Listings | Read | R2B ms | R3 ms | R2B median (range) | R3 median (range) | Change | SQL |
| ---: | --- | --- | --- | --- | --- | ---: | ---: |
| 500 | session | 4.5, 6.2, 8.8 | 7.8, 8.3, 7.5 | 6.2 (4.5–8.8) | 7.8 (7.5–8.3) | +26.3% | 0 |
| 500 | overview | 23.7, 28.0, 31.9 | 40.6, 37.2, 43.1 | 28.0 (23.7–31.9) | 40.6 (37.2–43.1) | +45.0% | 4 |
| 500 | search | 33.5, 31.2, 30.0 | 34.8, 37.9, 37.5 | 31.2 (30.0–33.5) | 37.5 (34.8–37.9) | +20.1% | 3 |
| 500 | keyword | 40.2, 39.2, 36.4 | 50.5, 45.0, 48.7 | 39.2 (36.4–40.2) | 48.7 (45.0–50.5) | +24.0% | 0 |
| 500 | bm25 | 43.7, 37.6, 41.9 | 46.0, 43.0, 35.3 | 41.9 (37.6–43.7) | 43.0 (35.3–46.0) | +2.6% | 0 |
| 500 | four | 128.4, 130.5, 101.0 | 124.8, 133.4, 211.7 | 128.4 (101.0–130.5) | 133.4 (124.8–211.7) | +3.9% | — |
| 5,000 | session | 5.9, 5.3, 5.5 | 9.1, 6.6, 8.1 | 5.5 (5.3–5.9) | 8.1 (6.6–9.1) | +48.4% | 0 |
| 5,000 | overview | 123.6, 195.5, 196.1 | 377.8, 300.8, 307.5 | 195.5 (123.6–196.1) | 307.5 (300.8–377.8) | +57.3% | 4 |
| 5,000 | search | 180.3, 183.6, 191.0 | 371.9, 333.0, 295.1 | 183.6 (180.3–191.0) | 333.0 (295.1–371.9) | +81.4% | 3 |
| 5,000 | keyword | 367.2, 351.4, 356.7 | 517.7, 574.9, 525.2 | 356.7 (351.4–367.2) | 525.2 (517.7–574.9) | +47.2% | 0 |
| 5,000 | bm25 | 373.8, 361.6, 291.1 | 567.4, 604.1, 630.2 | 361.6 (291.1–373.8) | 604.1 (567.4–630.2) | +67.1% | 0 |
| 5,000 | four | 820.8, 745.7, 784.6 | 1440.6, 1533.8, 1654.8 | 784.6 (745.7–820.8) | 1533.8 (1440.6–1654.8) | +95.5% | — |
| 10,000 | session | 6.5, 5.4, 4.0 | 5.1, 5.6, 5.8 | 5.4 (4.0–6.5) | 5.6 (5.1–5.8) | +3.3% | 0 |
| 10,000 | overview | 441.6, 391.2, 426.0 | 398.0, 392.1, 384.8 | 426.0 (391.2–441.6) | 392.1 (384.8–398.0) | -8.0% | 4 |
| 10,000 | search | 421.5, 422.4, 394.8 | 414.9, 431.4, 401.8 | 421.5 (394.8–422.4) | 414.9 (401.8–431.4) | -1.6% | 3 |
| 10,000 | keyword | 807.3, 825.9, 833.0 | 804.6, 843.9, 817.6 | 825.9 (807.3–833.0) | 817.6 (804.6–843.9) | -1.0% | 0 |
| 10,000 | bm25 | 667.1, 735.0, 842.8 | 1086.1, 899.9, 733.6 | 735.0 (667.1–842.8) | 899.9 (733.6–1086.1) | +22.4% | 0 |
| 10,000 | four | 1717.1, 1549.5, 1858.4 | 2053.2, 1816.6, 2151.2 | 1717.1 (1549.5–1858.4) | 2053.2 (1816.6–2151.2) | +19.6% | — |

### Repeated reader comparison

| Listings | Read | R2B ms | R3 ms | R2B median (range) | R3 median (range) | Change | SQL |
| ---: | --- | --- | --- | --- | --- | ---: | ---: |
| 500 | session | 4.1, 3.0, 3.8 | 5.0, 3.9, 3.7 | 3.8 (3.0–4.1) | 3.9 (3.7–5.0) | +3.2% | 0 |
| 500 | overview | 22.2, 24.3, 27.0 | 19.8, 24.0, 18.9 | 24.3 (22.2–27.0) | 19.8 (18.9–24.0) | -18.2% | 4 |
| 500 | search | 20.8, 23.8, 28.2 | 19.0, 19.9, 21.6 | 23.8 (20.8–28.2) | 19.9 (19.0–21.6) | -16.6% | 3 |
| 500 | keyword | 33.1, 33.3, 37.4 | 22.6, 24.4, 24.7 | 33.3 (33.1–37.4) | 24.4 (22.6–24.7) | -26.6% | 0 |
| 500 | bm25 | 37.5, 36.1, 37.1 | 22.1, 25.2, 27.4 | 37.1 (36.1–37.5) | 25.2 (22.1–27.4) | -32.0% | 0 |
| 500 | four | 73.6, 70.4, 70.7 | 80.2, 66.0, 120.0 | 70.7 (70.4–73.6) | 80.2 (66.0–120.0) | +13.4% | — |
| 5,000 | session | 5.4, 5.0, 4.7 | 5.6, 5.3, 5.1 | 5.0 (4.7–5.4) | 5.3 (5.1–5.6) | +5.2% | 0 |
| 5,000 | overview | 180.6, 184.0, 192.2 | 203.7, 184.8, 191.2 | 184.0 (180.6–192.2) | 191.2 (184.8–203.7) | +3.9% | 4 |
| 5,000 | search | 195.3, 180.2, 178.9 | 185.9, 190.7, 178.5 | 180.2 (178.9–195.3) | 185.9 (178.5–190.7) | +3.2% | 3 |
| 5,000 | keyword | 352.5, 346.6, 342.5 | 360.8, 349.0, 345.7 | 346.6 (342.5–352.5) | 349.0 (345.7–360.8) | +0.7% | 0 |
| 5,000 | bm25 | 358.1, 341.8, 162.4 | 370.4, 327.8, 201.0 | 341.8 (162.4–358.1) | 327.8 (201.0–370.4) | -4.1% | 0 |
| 5,000 | four | 479.8, 487.5, 505.5 | 521.1, 517.3, 524.8 | 487.5 (479.8–505.5) | 521.1 (517.3–524.8) | +6.9% | — |
| 10,000 | session | 17.4, 19.0, 4.8 | 4.8, 5.8, 5.7 | 17.4 (4.8–19.0) | 5.7 (4.8–5.8) | -67.1% | 0 |
| 10,000 | overview | 410.4, 363.6, 335.3 | 327.0, 311.0, 400.2 | 363.6 (335.3–410.4) | 327.0 (311.0–400.2) | -10.1% | 4 |
| 10,000 | search | 374.4, 361.1, 375.8 | 369.0, 373.6, 324.5 | 374.4 (361.1–375.8) | 369.0 (324.5–373.6) | -1.4% | 3 |
| 10,000 | keyword | 444.2, 516.1, 538.5 | 673.6, 454.6, 382.6 | 516.1 (444.2–538.5) | 454.6 (382.6–673.6) | -11.9% | 0 |
| 10,000 | bm25 | 384.2, 396.8, 452.7 | 412.5, 400.1, 455.4 | 396.8 (384.2–452.7) | 412.5 (400.1–455.4) | +4.0% | 0 |
| 10,000 | four | 1351.7, 1088.1, 1184.2 | 985.1, 880.9, 981.3 | 1184.2 (1088.1–1351.7) | 981.3 (880.9–985.1) | -17.1% | — |

With the other benchmark and regression processes finished, the repeated 5,000-row overview changed by +3.9%, search by +3.2% and four overlapping reads by +6.9%, versus +57.3%, +81.4% and +95.5% in the first series. At 500 rows the repeated concurrent median rose from 70.7 to 80.2 ms (+13.4%, ranges overlap). At 10,000 it fell from 1,184.2 to 981.3 ms (−17.1%). The repeated 10,000 BM25 median rose 4.0%. Both rankers produced identical signatures. The unchanged session, overview and search query counts were 0, 4 and 3. The size and direction of the changes vary, including in code that never touches the importer. No repeatable large reader regression was isolated to the two changed modules. These small samples cannot rule out lesser changes. The second dense series took 2.791, 2.977 and 2.851 seconds on R2B and 0.089, 0.096 and 0.100 seconds on R3. Evidence and statement counts still matched their respective first series.

## Regression and recovery

The first 13 characterization cases passed against R2B. The expanded baseline then passed 15 behavior cases and failed only the SQL growth assertion. At 513 unique listings it used 1,028 initial and 1,541 repeat calls. The same assertion now checks 8 and 11 with no timing threshold. All 18 R3 tests in `backend/tests/test_r3_ingestion.py` passed on the final implementation.

| Check | Result |
| --- | --- |
| Empty, one, 255, 256, 257 and 513 inputs | Counts, ordered generated IDs, unchanged repeat writes, skipped input and run shape preserved |
| Mixed, nonconsecutive repeated IDs, nulls, existing ORM references | First timestamps, last observation and aliases preserved. A second test verifies 270 loaded objects across batches with no lazy SELECT |
| Fixture, non-fixture, different source, board and EU board | Five distinct keys retained with stable updates |
| Company matching and evidence | Source and fixture exclusions precede independent 200/201 cutoffs. Candidate order, original titles across batches, repeated reviews and manual-only evidence preserved |
| Later invalid row and source failure | Rollback leaves original title and run count intact. Fixed replay inserts 519 and updates one. Source errors keep partial evidence. Cooldown checked directly without a remote fetch |
| Two concurrent owners | Overlapping same-board claim rejected before fetch. Independent board completes. Two direct competing insert batches produce 30 inserts and 30 updates in total |
| Two marked workspace databases | Both claim the same board simultaneously. Only the seeded owner sees the cross-provider review. Private planning state, application package and history remain unchanged. A separate connected smoke covers browser isolation |

The 101 affected checks overlap the full suite. The complete 1,981-test result contains all 1,963 R2B identities, including 27 R1 and 39 R2 cases, plus 18 R3 cases. No failures or skips. All five independent R1 probes, the same 11 frontend unit tests and 15 Playwright scenarios including desktop and mobile axe, both connected operator journeys, workspace smoke and legacy Node checks passed. Ruff checked backend and scripts, with formatting verified on the five R3 Python files. Frontend lint, format, typecheck and production build passed. The existing Starlette TestClient deprecation warning remains. Publication checks cover the allowlist, hash manifest, linked documents and local audit only.

## Rerunning locally

Use an existing clean Windows test checkout with the locked Python 3.11 environment, existing local PostgreSQL 17 binaries and a built frontend for the connected checks. No operator environment file. Run from the root. Labels must be fresh alphanumeric strings. Each command creates an exclusive private JSONL result. No supplied database URL or provider configuration is needed.

```powershell
& .venv\Scripts\python.exe scripts/benchmark_ingestion.py candidate1 --runs 3
& .venv\Scripts\python.exe scripts/benchmark_ingestion_readers.py readers1
```

For paired reproduction, use the same two benchmark scripts with the two R2B runtime modules in a disposable local copy, then repeat on R3 with new labels. Keep machine load, sizes, data, warm-ups and PostgreSQL settings comparable. Ports 45455 and 45456 must be free. The two-workspace integration test uses 45458 and 45459. The reusable harness verifies loopback, role, marked database, ownership and cluster directory before migration and teardown. It provisions the existing R2A owner marker only in an empty disposable database.

Use the repository's guarded baseline runner with a fresh marked PostgreSQL test cluster as described in the [regression guide](REGRESSION_BASELINE.md). The following commands reproduce the focused selection and full run.

```powershell
& .venv\Scripts\python.exe scripts/v2_baseline.py targeted backend/tests/test_r3_ingestion.py backend/tests/test_r1_correctness.py backend/tests/test_r2_ownership.py backend/tests/test_r2_recovery.py backend/tests/test_postgres.py backend/tests/test_discovery_expansion_postgres.py backend/tests/test_standing_discovery.py
& .venv\Scripts\python.exe scripts/v2_baseline.py full
```

Use separate fresh test clusters for the two invocations. See the [R2A report](R2A_WORKSPACE_OWNERSHIP.md) for connected smoke commands. See [R2B](R2B_EXECUTION_RECOVERY.md) for execution recovery limits. Never run these fixtures against operational data.

## Limits and rollback

The timing evidence is local. Wide text, many independent companies with large histories, mixed exclusion groups, concurrent cross-provider writes and database resource pressure can change the result. Grouped reads use a READ COMMITTED snapshot per query. Concurrent external catalogue changes can therefore be observed at different boundaries than with row-wise probes. No new isolation or cross-board snapshot guarantee is asserted. The 201-row cap bounds returned candidates per key, but PostgreSQL may still scan or sort many matching rows. The broad workload improved without adding a migration. Check real query plans before proposing an index.

For rollback, finish or abort local in-flight transactions and restore both runtime modules from the R2B parent together. The previous implementation can read the same rows and evidence. No data rewrite, constraint change, database downgrade or change to STOP and approval state is required. Keep the existing isolation and recovery controls in place. R4 remains separate.
