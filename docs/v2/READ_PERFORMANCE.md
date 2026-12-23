# Authenticated read comparison

F002 covers CP142 and CP171. This is a local Windows measurement with synthetic PostgreSQL records. It is not a hosted load test. Pilot acceptance remains open. An initial proposed review target is no more than a 10% warm median increase against R12D at the same size and concurrency. The team has not adopted that target.

## Alternating comparison

The same machine ran three independent Python 3.11 processes. Isolated imports of changed backend modules from local Git objects used R11C 6f2af4e and R12D f43e87c. The third process ran the read changes above 7917759. Each got a separate disposable PostgreSQL cluster, identical recorded fixture, authenticated clients, profile, clock and report ranges. No checkout switch or external request was needed. Use the R11 report seed, add 50 twice-revised interviews to the original one and pad to each catalogue size with four backend internships for every AI internship. Use the recorded five originals, two follow-ups and two responding threads. Each read checks 51 interviews, all discoveries, five originals and 40% response. Compare counts, response statistics, application statistics, window, coverage and simulation flag across revisions, plus dashboard list sizes and displayed company and title where paginated. Compare digest month counts. Drill-down requires five originals. IDs for separately generated sessions are not compared byte for byte.

One initial request group establishes equivalence before the warm pairs. For each size, endpoint and reader count, reverse order on alternate repeats and rotate which version goes first. Use eight warm repetitions for dashboard and report, three for drill-down and the weekly digest. A barrier releases four authenticated clients together. Other processes remain idle during the measured call. Time covers ASGI request through decoded JSON, not network or paint. Cold means the first group of a workload after setup, without flushing OS or database caches. Fixture setup, garbage collection and profiling are outside the timer. There were 288 groups. SQL counts use the engine cursor listener. RSS is sampled process memory, not database or total system memory. No p95 is inferred. The optional dependency cache was being copied during part of the comparison. Variation and background load limit attribution.

Each time cell is first / warm median (range) in milliseconds. SQL and peak MiB use R11C / R12D / candidate order. Delta compares warm medians against R12D.

| Jobs | Workload | Readers | R11C | R12D | Candidate | SQL | Peak MiB | Delta |
|---:|---|---:|---|---|---|---|---|---:|
| 500 | report | 1 | 30.8 / 25.4 (20.4–36.9) | 29.7 / 26.3 (21.6–36.9) | 27.3 / 26.2 (18.2–30.4) | 18 / 18 / 18 | 168 / 168 / 169 | -0.5% |
| 500 | report | 4 | 132.1 / 76.9 (72.0–93.6) | 209.5 / 79.7 (75.3–87.7) | 128.7 / 60.8 (58.5–69.3) | 72 / 72 / 72 | 172 / 172 / 172 | -23.7% |
| 500 | dashboard | 1 | 54.3 / 51.3 (47.3–66.6) | 55.4 / 49.2 (47.2–54.4) | 41.1 / 37.5 (36.1–44.4) | 20 / 20 / 20 | 172 / 172 / 172 | -23.8% |
| 500 | dashboard | 4 | 201.7 / 239.0 (204.5–309.8) | 203.9 / 220.9 (181.7–296.0) | 155.9 / 178.1 (131.3–232.4) | 80 / 80 / 80 | 175 / 175 / 175 | -19.4% |
| 500 | details | 1 | 22.8 / 21.1 (20.9–21.3) | 22.3 / 22.8 (21.6–23.1) | 22.9 / 22.0 (20.7–22.7) | 18 / 18 / 18 | 175 / 175 / 175 | -3.7% |
| 500 | details | 4 | 93.4 / 82.9 (80.6–112.8) | 149.5 / 108.1 (75.4–134.0) | 79.5 / 78.2 (75.7–140.2) | 72 / 72 / 72 | 175 / 175 / 175 | -27.7% |
| 500 | digest | 1 | 170.0 / 123.0 (80.9–145.4) | 188.7 / 91.6 (77.9–128.4) | 119.0 / 73.3 (64.0–91.0) | 104–110 / 99–102 / 99–102 | 175 / 175 / 175 | -19.9% |
| 10000 | report | 1 | 245.1 / 188.3 (165.5–244.6) | 312.3 / 181.0 (148.6–288.2) | 109.5 / 81.9 (68.8–138.2) | 18 / 18 / 18 | 199 / 199 / 193 | -54.8% |
| 10000 | report | 4 | 727.6 / 832.2 (698.5–965.3) | 763.5 / 830.4 (718.8–1186.4) | 347.2 / 474.5 (300.3–556.5) | 72 / 72 / 72 | 220 / 222 / 201 | -42.9% |
| 10000 | dashboard | 1 | 778.3 / 922.3 (759.4–1096.8) | 883.5 / 949.2 (790.3–1116.9) | 582.9 / 497.4 (382.1–629.5) | 20 / 20 / 20 | 208 / 224 / 208 | -47.6% |
| 10000 | dashboard | 4 | 3454.0 / 3445.3 (2459.6–4977.3) | 3837.0 / 2923.4 (2376.8–3868.1) | 1733.8 / 1585.5 (1217.4–2338.2) | 80 / 80 / 80 | 230 / 254 / 237 | -45.8% |
| 10000 | details | 1 | 313.1 / 213.2 (172.6–264.3) | 188.6 / 271.0 (165.1–289.7) | 173.6 / 237.0 (146.0–255.5) | 18 / 18 / 18 | 208 / 208 / 196 | -12.5% |
| 10000 | details | 4 | 501.9 / 598.1 (515.0–877.3) | 652.6 / 560.7 (540.7–583.4) | 869.7 / 568.3 (553.5–628.9) | 72 / 72 / 72 | 205 / 205 / 190 | +1.4% |
| 10000 | digest | 1 | 756.9 / 423.2 (332.3–462.7) | 318.0 / 265.8 (214.6–395.2) | 161.2 / 190.2 (121.6–232.3) | 104–110 / 99–102 / 99–102 | 204 / 206 / 192 | -28.4% |

## Interpretation

The earlier large gap between R11 and R12 did not reproduce consistently when order was alternated. At 10,000 jobs both historical versions took about 830 ms for four reporting clients. The new median was 475 ms. The dashboard fell from 2.92 to 1.59 seconds for four clients. Drill-down rose 1.4% against R12D with only three warm observations. Repeat with more pairs and measure serialization before treating that change as a trend.

In a separate profiled request, full-catalogue deep copying used 0.95 s of 1.80 s in opportunities. The read path now copies each listing and each mutable match before computing fresh policy. Legacy callers retain full copy semantics. The profiled projection took 0.75 s afterward. Analytics used to create a detail record for every discovery even for counts. The summary now groups the deduplicated non-thread events by instant, keeping the same time window, requested cutoff and simulation filter. Profiled gather fell from 230 to 113 ms and summarize from 51 to about 1 ms. Detail records still use the original identity and the same event generator. Authorization, membership, snapshot isolation and post-read checks are unchanged. No cross-request cache or index was added.

## Additional paired fixtures

A separate pre-change and post-change run used the existing synthetic search and rule fixtures with one initial group and three warm observations. R5 means single-client search, four means concurrent search, legacy is the earlier planning preview, manual is the five-review rehearsal and duplicate is replay. The lighter dashboard has no R11 event history. These timings are sequential controls. They have less statistical strength than the alternating comparison.

| Jobs | Workload | Before ms | SQL | MiB | After ms | SQL | MiB |
|---:|---|---|---:|---:|---|---:|---:|
| 500 | R5 | 122.1 / 92.6 (88.2–124.4) | 8 | 160.8 | 109.9 / 119.7 (118.5–120.7) | 8 | 161.7 |
| 500 | four | 407.3 / 289.2 (283.5–348.3) | 32 | 166.6 | 478.1 / 288 (257.1–291) | 32 | 166.2 |
| 500 | legacy | 66.2 / 97.6 (69.9–99.1) | 9 | 165.5 | 110.8 / 63.3 (63–72.8) | 9 | 166.2 |
| 500 | dashboard | 59.3 / 49.8 (46.6–62.9) | 10 | 165.6 | 27.4 / 24.5 (21.9–28.4) | 10 | 166.2 |
| 500 | insights | 21.4 / 13.7 (13.1–14.3) | 9 | 165.6 | 13.2 / 12.1 (11.9–12.4) | 9 | 166.2 |
| 500 | preview | 84.4 / 87.1 (80.4–87.1) | 27 | 166.6 | 85.5 / 77.9 (77.8–78.8) | 27 | 166.9 |
| 500 | manual | 258.5 / 234.4 (194.3–240.8) | 243 | 166.9 | 233.4 / 214.6 (202.7–225.1) | 243 | 167.7 |
| 500 | duplicate | 8.7 / 11.1 (8.5–11.2) | 7 | 166.9 | 7.9 / 10.3 (8.4–12.3) | 7 | 167.7 |
| 10000 | R5 | 1387.1 / 1809.7 (1769.6–1999.3) | 8 | 225.9 | 2062.7 / 1387.5 (1092.8–1424.4) | 8 | 226.6 |
| 10000 | four | 6877.0 / 4641.6 (4561.3–5547.1) | 32 | 354.1 | 5501.4 / 5201.7 (5044.2–5320.8) | 32 | 345.8 |
| 10000 | legacy | 1030.1 / 1271.8 (1253.8–1682.9) | 9 | 240.2 | 1326.4 / 1223.9 (1058.1–1321.7) | 9 | 245.4 |
| 10000 | dashboard | 395.2 / 567.8 (412.6–732.2) | 10 | 237.0 | 218.4 / 238.1 (233.3–244.3) | 10 | 238.4 |
| 10000 | insights | 57.8 / 65.9 (59.8–69.3) | 9 | 234.5 | 65.9 / 56.1 (54.4–56.7) | 9 | 238.4 |
| 10000 | preview | 1211.7 / 1459.3 (1435.7–1908.8) | 27 | 243.9 | 1423.3 / 1333.9 (1306.6–1591.2) | 27 | 249.9 |
| 10000 | manual | 1679.0 / 1998.1 (1441.5–2078.5) | 243 | 244.6 | 2035.6 / 2194.3 (2105.3–2211) | 243 | 250.2 |
| 10000 | duplicate | 10.5 / 9.8 (9.4–11.2) | 7 | 232.2 | 8.3 / 8.1 (7.5–8.4) | 7 | 236.2 |

The 10,000-job concurrent search median increased about 12%, the rehearsal about 10%, and the 500-job single search about 29%. The search path was unchanged. Repeat with alternating processes and per-stage measurements of rank, queue waits, serialization and pool checkout before attributing these differences. Preview still uses 27 calls including seven contact and seven outreach reads. The five-review control still uses 243 including 18 lock calls and repeated ownership, profile, recipient and planning reads. Replay still uses seven. Keep authority refresh, locks and per-item evidence. The digest used 99–102 on this fixture. A fresh query-plan and provider-backed membership comparison is still required before accepting pilot performance.

Rollback restores the full detail calculations and full projection copies. There is no schema, data, grant or task migration. Regression checks are in backend/tests/test_completion_reads.py and scripts/evaluate_reports.py. Store timing samples and synthetic screenshots only in a new ignored run folder.
