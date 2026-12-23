# R12C · Offline evaluation and CI

## Running the checks

Use a clean host without an operator environment file. Use locked Python 3.11 with assistant, intelligence and dev groups, Node 22.12 or newer, installed frontend dependencies, local Chromium fixtures and PostgreSQL 17 binaries. Reserve loopback ports used by the existing runners. The main regression owns a private cluster on 55436. It checks the data directory, owner, disposable marker and host before migrations. Its volatile settings are for the expendable pytest cluster only. Worker crash and retention rehearsals use the normal disposable clusters.

~~~powershell
.\.venv\Scripts\python.exe -B scripts\offline_quality.py --quick
.\.venv\Scripts\python.exe -B scripts\offline_quality.py --full
~~~

Both write a fresh private eval directory. Use the printed report.json path. Read the final exit and complete fields. An interrupted or still-running report is incomplete. Exit zero allows the explicitly named existing format findings and unavailable optional adapters. Exit one means a failed check and two indicates a missing prerequisite or invalid command. Results contain finite summaries, durations, revision, tool mode, per-suite counts and connection denials. Python socket guards cover non-loopback connections and the connected browser fixtures have route guards. These are application observations, with no machine-wide packet capture. No hosted calls, model downloads, public export or CI trigger are part of the command.

Treat each script without case-level results as one invocation. Repeated setup, labels, controls and browser journeys exercise overlapping capabilities. Do not sum them with pytest, unit or end-to-end test counts. The selected 45 pytest cases in quick and the 76 affected cases are subsets. Private R1 reproductions ran separately. Their public regression equivalents are in test_r1_correctness.py. The 35-command earlier inventory included four private probes and two Node checks. The full command reuses the Node checks and 29 remaining R1–R10 entries with per-run output isolation, then adds R11 and R12. Run-specific private screenshots and synthetic fixtures stay outside the release.

## Quality measurements

The historical six held-out queries and 30 pairs still reproduce archived nDCG@3 and precision@2 of 0.8935 and 0.8333 for keyword and semantic, and 0.8395 and 0.6667 for hybrid. Only keyword ran against those original inputs here. Other historical values are recomputed from saved rankings. The original data, report and default product weights remain unchanged.

The following quick-run results use separate R5 splits. Relevance and recall are macro averages over the indicated queries. Diversity means distinct returned listing IDs in the top three slots across those queries. It does not establish employer diversity.

| Split | Queries | Ranking | nDCG@3 | Precision@2 | Recall@10 | Distinct / slots | Median ms |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| Development | 2 | keyword | .64804 | .75 | .91667 | 6/6 | 5.142 |
| Development | 2 | BM25 | .64804 | .75 | .91667 | 6/6 | 2.478 |
| Held out | 6 | keyword | .54438 | .50 | .83929 | 16/18 | 2.988 |
| Held out | 6 | BM25 | .66506 | .50 | .83929 | 18/18 | 2.318 |

End-to-end testing exercised 15 method and policy combinations on the same 19 listings. The review policy gave 4 matches, 7 for review and 8 excluded. There were 0/120 hard-conflict promotions and 0/95 false exclusions among expected matches, counting repeated policy exposures. Median request time was 40.47 ms. Keyword and BM25 were available. Flagged model options used the recorded deterministic fallback. MiniLM, learned reranking and real hosted inference have no new result. There are no approved temporally separated feedback pairs or independent test cohort. The eligibility gate therefore declines training. No synthetic weights were promoted.

Both commands exited zero. A staging guard caught a destination-only edit to the protected R6 evaluator. The original script was restored byte for byte. The wrapper now selects the one new uniquely named private output and extracts only aggregates. All 50 cases passed again through this corrected branch. The timed full run preceded this evidence-routing correction. Full took 2,059.53 seconds with 45 passing entries and the one tracked Python formatting comparison. Ruff lint passed. The same eight existing files still need formatting. All 2,302 Python tests passed with no skips and the existing Starlette warning. The 2,291 R11C node IDs and their markers matched exactly. Vitest passed 15 cases and Playwright passed 15 scenarios. Type checking, frontend lint, formatting and production build passed.

All 50 original assistant cases passed with LangGraph 1.3.5, no skips and zero real inferences. R7 tested fake-only decisions and uncertain outcomes. R8 checked historical document bytes, evidence and damaged controls. R9 covered recovery and eager Celery with no Redis service. The independent Python proof passed separately. R10 retained the five ordered drafts. Both R10 templates reached the R11 services, with replay and rollback tested. The reports fixture distinguished five original enquiries, two follow-ups and two responders, 40% and 12 hours. The separate period case returned 99 hours. Access, refusal and integrity assertions gate the command. Recorded external attempts were zero. No independent human review of model quality took place.

## Operations and diagnosis

GET /student/live is a loopback liveness signal with one boolean. Existing authenticated GET /api/v2/aurora/health checks the database and primary Alembic revision 0005, then reports pending count, oldest age, held and failed counts, degraded and overdue source checks, transport, broker, local fallback and monitoring coverage. Migration read failure returns a bounded unavailable result. If tenant binding itself cannot be verified, access can fail before readiness. Readiness does not certify every optional schema or an external service. Optional broker, providers and trace exporters stay off. No metrics database or new log retention was added.

Job views carry a short correlation value. An authorized job GET also returns X-Job-Correlation and the independent consumer emits the corresponding structured event. Labels are bounded. Keep correlations out of metric label sets. Synthetic errors and sentinel values exercise closed vocabulary logging and migration failure. Screenshot, task and export evidence is restricted to synthetic inputs. The application has no external collector here.

The unchanged R9 browser command ran in 111.05 seconds alone and 102.33 seconds alongside 74 tests on a separate cluster. Both widths passed the original expiry and no-stale-notice assertions, keyboard, axe and overflow checks. The prior R11 timeout did not reproduce in these two trials. There was no timeout change or retry policy.

## Performance

The initial Overview route requested zero planner JavaScript assets. Navigating to Calendar requested one in actual Chromium. Keep the existing lazy route despite the R11 size growth from 11.55 to 35.02 kB. Weekly reports previously gathered the same facts twice. One dictionary now lives for a single digest call, keyed to the owner, transaction session, input objects, cutoff and rehearsal mode. Separate windows and membership checks remain, and status counters are copied before adjustment.

Each cell gives the median and range in milliseconds after one warm-up and three samples, SQL statements per sample and maximum sampled process RSS in MiB. The first workload uses ranking and R10 controls. Four means four simultaneous ranking readers. The second includes R11 activity and interview history. Suffix 1 means one reader or one digest. Suffix 4 is wall time for the entire four-reader group, with aggregate SQL. The two dashboard workloads have different fixture content.

| Listings | Operation | R11C ms (range) | SQL | MiB | R12 ms (range) | SQL | MiB |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | R5 | 75.8 (65–79.6) | 8 | 162.1 | 177.2 (173.2–223) | 8 | 161.6 |
| 500 | four | 225.8 (221.3–238) | 32 | 167.6 | 892 (883.4–914.5) | 32 | 166.6 |
| 500 | legacy | 59 (58–59.6) | 9 | 167.5 | 204.2 (156.9–207) | 9 | 166.4 |
| 500 | dashboard | 45.1 (32.8–48) | 10 | 167.5 | 104.1 (97.3–121.3) | 10 | 166.6 |
| 500 | insights | 14.8 (14.5–15.8) | 9 | 167.6 | 42.3 (41.1–48.1) | 9 | 166.6 |
| 500 | preview | 90.6 (79.7–101.5) | 27 | 167.6 | 291.9 (232–295.4) | 27 | 166.7 |
| 500 | manual | 333 (265.6–342.6) | 243 | 167.9 | 707.7 (666.4–742.5) | 243 | 167.3 |
| 500 | duplicate | 11.1 (9.9–13.2) | 7 | 167.9 | 30.3 (28.2–33.3) | 7 | 167.3 |
| 10000 | R5 | 1108.6 (1095.6–1126.6) | 8 | 228.0 | 3419 (3370.3–3569.9) | 8 | 228.4 |
| 10000 | four | 5171.3 (4972.8–5873.5) | 32 | 360.6 | 15917.8 (13686.6–16001) | 32 | 370.7 |
| 10000 | legacy | 1693.1 (1156.2–1858.7) | 9 | 247.7 | 3405.6 (3281.1–3536) | 9 | 247.0 |
| 10000 | dashboard | 685.1 (537.5–694.2) | 10 | 244.4 | 1395.9 (1371.9–1436.2) | 10 | 243.7 |
| 10000 | insights | 104.9 (87.1–144.1) | 9 | 239.9 | 211.8 (189.6–233.8) | 9 | 240.2 |
| 10000 | preview | 1424.4 (1324.9–1474) | 27 | 250.5 | 4116.4 (3921.8–4165.3) | 27 | 247.8 |
| 10000 | manual | 1809.2 (1796.7–1863.4) | 243 | 250.7 | 4480.9 (4464.7–4558.7) | 243 | 228.6 |
| 10000 | duplicate | 8.5 (7.9–9.8) | 7 | 238.2 | 26.2 (18.8–28.6) | 7 | 215.2 |
| 500 | dashboard1 | 52.5 (52.2–61.6) | 20 | 168.9 | 186.2 (169.7–189.1) | 20 | 168.9 |
| 500 | dashboard4 | 220.8 (197.5–253.4) | 80 | 174.4 | 686.4 (566.9–757.6) | 80 | 174.2 |
| 500 | agenda1 | 21.5 (19.4–23.2) | 9 | 174.3 | 55 (51.7–66.2) | 9 | 174.1 |
| 500 | agenda4 | 89.6 (80.1–97.1) | 36 | 174.6 | 179.5 (148.8–216) | 36 | 174.2 |
| 500 | report1 | 25.9 (24–38.4) | 18 | 174.5 | 79 (73.9–82.4) | 18 | 174.1 |
| 500 | report4 | 113.4 (98.9–127.1) | 72 | 174.6 | 281.3 (250.9–291.9) | 72 | 174.4 |
| 500 | details1 | 33.2 (30.3–44.3) | 18 | 174.5 | 81.2 (79.8–83.5) | 18 | 174.3 |
| 500 | details4 | 144.9 (137.9–152.9) | 72 | 174.7 | 316.9 (300.7–328.2) | 72 | 174.4 |
| 500 | digest1 | 121.1 (104.3–122.8) | 106–110 | 174.8 | 264.1 (187.5–282.4) | 100–102 | 174.8 |
| 10000 | dashboard1 | 592.9 (580.8–642.7) | 20 | 219.9 | 2003 (1957.3–2037) | 20 | 220.0 |
| 10000 | dashboard4 | 3079.5 (3063.7–3220.1) | 80 | 268.3 | 8010.9 (7615–8629.8) | 80 | 270.5 |
| 10000 | agenda1 | 18.7 (18.3–20.2) | 9 | 236.4 | 54.3 (42–57) | 9 | 237.7 |
| 10000 | agenda4 | 66 (62.3–67.7) | 36 | 230.4 | 208.5 (200.8–238.3) | 36 | 233.8 |
| 10000 | report1 | 127.4 (121.4–129.2) | 18 | 226.4 | 569.2 (431.4–575.3) | 18 | 228.0 |
| 10000 | report4 | 470.1 (464.6–474.5) | 72 | 230.4 | 2239.2 (1851.2–2337.6) | 72 | 230.3 |
| 10000 | details1 | 143.2 (142.8–184.7) | 18 | 228.9 | 483.6 (459.6–544.2) | 18 | 229.3 |
| 10000 | details4 | 626.5 (609.9–737.2) | 72 | 231.0 | 2266.4 (2114.3–2356.4) | 72 | 230.6 |
| 10000 | digest1 | 538.5 (335.4–556.3) | 106–110 | 228.9 | 745.1 (712.9–831.4) | 100–102 | 230.5 |


The earlier R11 report quoted 709, 255 and 816 ms for dashboard, analytics and digest at 10,000 listings. The fresh same-fixture baseline is the left column. The initial R12 wall times regressed materially. Even the unchanged ranking control rose from 1109 to 3419 ms, with eight SQL statements both times. R10 retained 27, 243 and 7 statements for preview, manual five-draft rehearsal and replay. Digest reads fell from 106–110 to 100–102 on the large fixture. There is no basis for claiming a latency improvement from fewer queries. To investigate, two more pairs used the unchanged private fixture and reloaded only the modified application modules from R11C for the reference in fresh processes. Neither checkout nor index was switched. Each pair used the same columns and sampling as above. Pair one ran the reference first. Pair two ran the candidate first.

| Listings | Operation | R11C ms (range) | SQL | MiB | R12 ms (range) | SQL | MiB |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 10000 | dashboard1 | 807.1 (778.3–978.9) | 20 | 211.0 | 647 (592.1–716.7) | 20 | 209.8 |
| 10000 | dashboard4 | 2413.8 (2378.7–2516.2) | 80 | 262.7 | 2859 (2697–2950.7) | 80 | 258.1 |
| 10000 | report1 | 132.8 (127.2–136.7) | 18 | 225.0 | 245.2 (180.4–258.2) | 18 | 225.7 |
| 10000 | digest1 | 320.3 (313.2–323.9) | 106–110 | 223.0 | 336.2 (242.3–413.7) | 100–102 | 224.7 |
| 10000 | dashboard1 | 602.8 (595.8–622.2) | 20 | 210.3 | 937.3 (888.4–1027.2) | 20 | 209.8 |
| 10000 | dashboard4 | 2622.9 (2470.7–2752.8) | 80 | 255.8 | 2976.2 (2400.2–3173.9) | 80 | 257.2 |
| 10000 | report1 | 128.2 (119.7–128.5) | 18 | 222.8 | 203.1 (145.8–235.3) | 18 | 225.4 |
| 10000 | digest1 | 304.3 (295.2–339) | 106–110 | 222.8 | 506.1 (240.6–541.1) | 100–102 | 223.4 |

The single dashboard changed direction between pairs. Four-reader dashboard medians were about 18% and 13% slower and report medians about 85% and 58% slower. Report SQL stayed at 18 and the digest ranges overlap. The host uses legacy local grants in these comparisons. The added member fence is inactive there. A single report still gathers once and no new SQL appeared. Timing attribution remains inconclusive, and the repeated analytics and contention signals warrant an isolated CPU profile before a larger pilot. These are local observations, without an estimate of production latency.

## Manual CI definition

The dispatch-only, contents-read workflow uses disposable PostgreSQL from installed binaries, pinned dependency locks, no service credentials and checkout without persisted credentials. Its single regression job runs the full command above and a separate publication audit. The preparation phase requires Python 3.11, Node 22, uv, PostgreSQL 17 and both browser revisions. Hosted provisioning and action execution have not been exercised. The definition was parsed locally and tested for minimal permissions, locked installs, no deployment and no n8n coupling. All five n8n definitions remain inactive. Use the following local audit command with a fresh private version. It does not publish.

~~~powershell
.\.venv\Scripts\python.exe scripts\build_release_candidate.py --audit-only --version 2.0.26
~~~
