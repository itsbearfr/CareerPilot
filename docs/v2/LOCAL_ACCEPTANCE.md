# Local latency and verification

## What was tested

The last full offline run used revision `8771d80` on Python 3.11.8. It completed with exit code zero. Of 62 checks, 61 passed and one listed eight existing formatting findings. The Starlette test client also reported a deprecation warning. All 2,479 Python tests passed with zero errors or skips. All 2,400 original Python test identities were retained. Vitest passed 21 cases and Playwright passed 15. The assistant evaluation passed 50 of 50 fixture cases without inference. External attempts were zero.

Two earlier browser cases passed on a fresh targeted rerun and in the final suite. A separate lost follow-up in the automation builder reproduced with a 750 ms delay. The normal and delayed cases passed after the stream fix, including narrow and wide layouts. See [the completion record](COMPLETION_STATUS.md) for the conditions that invalidate a pending follow-up.

A clean installation rehearsal at `5fbf6e6` used 796 public files, rebuilt from local caches, tested two personal restarts and exercised rollback. The student rehearsal used desktop and mobile widths of 1,440 and 390 pixels and checked restoration of 42 tables and seven files. This work used disposable data.

## Windows personal installation

A separate installation used local caches, installed Python and Chrome, a copied PostgreSQL 17 runtime and a new private data directory. Setup and normal launches have different entry points. Normal starts check the role, database, binding and five schema heads. The Start menu shortcut uses the windowless launcher. Only IPv4 loopback was listening for the app and database. No service, recurring task or provider was configured.

A separate trial exercised startup, shutdown and restart. The personal installation passed the binding check and browser Settings check. A copy of its initial empty backup opened on an isolated restore target. These checks cover recovery at setup time. No real user documents or historical operator data were imported.

The initial shortcut failed because server logging inspected a missing console stream. The corrected shortcut reached the workspace. An export test then reproduced loss of a browser-managed file on close. The launcher now copies recognized local downloads into the protected exports folder and shows the result. Tests with installed Chrome retained two distinct synthetic exports after close and rejected an unsupported file. The actual Settings download produced valid JSON after browser closure using an in-process app, disposable PostgreSQL database and an intercepted local browser route. No request went to the user's running session.

The focused run passed 48 tests across the desktop launcher, personal binding and release checks. The final quick offline run also completed with 45 smoke tests passed, four ranking checks passed, the eight historical formatting findings and zero external attempts. The focused tests cover no-console startup, allowed filenames, path rejection, interrupted downloads, collisions, busy backups and backup contents. These checks follow the full run and overlap it in part. Do not add the totals. See [daily use and backup](PERSONAL_WORKSPACE.md).

## What still requires evidence

See [subsequent integration checks](LOCAL_INTEGRATIONS.md) for updated model, project, worker and permission evidence.

At this checkpoint the register had 137 offline verifications across 182 capabilities. The 45 other rows include 12 partial, 19 simulated, eight externally unverified, four disabled and two requiring configuration. This leaves 62 additional offline verifications since the 75 at version 2.0.45.

- An independent screen-reader journey (CP035), consented independent temporal labels (CP149) and performance acceptance on target hardware (CP171) remain open.
- The other partial items need approved model assets or inference, a mailbox watch, selected-repository consent, a private versioned object store, an isolated n8n instance or a hosted runner. See the per-ID prerequisites in [the register](../../evaluation/capabilities_final.json).
- Synthetic examples and test transports do not demonstrate live delivery or synchronization. Keep them separate from personal data. Any use of live accounts, job boards, externally hosted services, worker infrastructure or publication needs its own scope and verification. The previous single-use discovery approval cannot be reused.

## CP171 and F002

This paired test compared an unchanged 2.0.45 source export (2faac78, 775 manifest entries) with an isolated development snapshot of the ranking changes committed in f76ba06. The ranking and identity modules in that snapshot match the commit. Later mailbox, label provenance, UI and test changes were outside this comparison. See [prior controls](READ_PERFORMANCE.md) for R11C and R12D. Absolute timings differ across runs on this shared Windows machine. Some local checks overlapped the comparison.

Both Python 3.11 processes had their own disposable PostgreSQL cluster, the same synthetic roles, same search and seven prepared contacts. One first invocation per workload preceded eight pairs in alternating order. First means first request for that case on a running service, with common fixture setup already done. Four readers started together and elapsed time includes the slowest response. Manual runs created five local drafts. Duplicate replay reused the corresponding original request. The authorization check after revocation returned 401 for all four readers on both builds at both sizes.

Values separated by a slash give control then candidate. Latency and spread are milliseconds. Paired change is the median of per-pair differences, while percent change compares warm medians. SQL counts cover one invocation or the whole reader group. Peak memory is maximum observed working set in MiB, including the Python service. A negative change means faster.

| Rows | Case × readers | First | Warm median | Paired change | Median change | Warm min–max | SQL | Peak MiB |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | search × 1 | 230.4 / 179.5 | 254.4 / 191.0 | -60.5 | -24.9% | 229.0–280.1 / 171.9–215.8 | 8 / 9 | 160.7 / 160.7 |
| 500 | search × 4 | 1025.8 / 826.4 | 978.3 / 763.3 | -214.3 | -22.0% | 935.1–1016.6 / 737.0–797.7 | 32 / 36 | 166.3 / 166.5 |
| 500 | dashboard × 1 | 96.1 / 95.0 | 87.0 / 84.5 | -3.1 | -2.8% | 80.5–96.0 / 80.9–93.7 | 10 / 10 | 166.2 / 166.4 |
| 500 | dashboard × 4 | 368.0 / 357.7 | 345.2 / 319.0 | -20.6 | -7.6% | 173.4–395.2 / 219.7–629.1 | 40 / 40 | 166.6 / 166.7 |
| 500 | analytics × 1 | 62.2 / 62.5 | 31.1 / 31.8 | 0.1 | +2.2% | 26.6–37.2 / 24.5–35.8 | 9 / 9 | 166.4 / 166.6 |
| 500 | analytics × 4 | 114.4 / 123.5 | 121.1 / 116.6 | 0.2 | -3.7% | 102.1–135.7 / 106.3–141.3 | 36 / 36 | 166.6 / 166.7 |
| 500 | preview × 1 | 348.6 / 290.3 | 353.6 / 276.8 | -74.7 | -21.7% | 303.6–376.0 / 257.0–339.5 | 27 / 27 | 167.2 / 167.6 |
| 500 | manual × 1 | 963.8 / 964.0 | 757.3 / 691.3 | -79.4 | -8.7% | 710.8–931.1 / 596.7–762.1 | 243 / 243 | 167.7 / 168.0 |
| 500 | duplicate × 1 | 24.8 / 21.4 | 23.7 / 24.1 | 1.2 | +1.6% | 21.6–30.3 / 21.5–29.8 | 7 / 7 | 167.7 / 168.0 |
| 10,000 | search × 1 | 4329.7 / 2880.7 | 4661.0 / 3268.1 | -1347.5 | -29.9% | 4503.6–4889.9 / 3160.4–3429.8 | 8 / 9 | 221.6 / 217.9 |
| 10,000 | search × 4 | 20765.4 / 14387.3 | 19696.7 / 14535.1 | -5301.4 | -26.2% | 18357.5–26578.6 / 13773.5–15317.3 | 32 / 36 | 369.8 / 356.8 |
| 10,000 | dashboard × 1 | 1055.6 / 1056.8 | 1059.0 / 1040.2 | -23.2 | -1.8% | 1022.3–1103.0 / 1027.1–1071.5 | 10 / 10 | 282.2 / 255.5 |
| 10,000 | dashboard × 4 | 4449.1 / 4523.4 | 4509.7 / 4406.0 | -104.0 | -2.3% | 4322.0–4743.9 / 4339.9–4519.5 | 40 / 40 | 279.8 / 247.9 |
| 10,000 | analytics × 1 | 65.9 / 60.8 | 60.2 / 58.1 | -2.0 | -3.5% | 53.4–76.6 / 54.7–62.6 | 9 / 9 | 278.0 / 247.1 |
| 10,000 | analytics × 4 | 211.7 / 213.6 | 197.3 / 195.3 | -0.8 | -1.0% | 183.1–213.2 / 186.3–221.4 | 36 / 36 | 277.2 / 247.2 |
| 10,000 | preview × 1 | 5105.3 / 4065.2 | 5228.8 / 3944.6 | -1287.4 | -24.6% | 5141.0–5449.0 / 3880.7–4041.8 | 27 / 27 | 269.5 / 258.1 |
| 10,000 | manual × 1 | 6028.3 / 4785.7 | 5766.5 / 4473.1 | -1276.9 | -22.4% | 5618.1–5920.1 / 4271.3–4730.4 | 243 / 243 | 267.8 / 255.8 |
| 10,000 | duplicate × 1 | 21.1 / 20.8 | 25.2 / 22.4 | -1.4 | -11.2% | 22.2–30.0 / 21.4–51.1 | 7 / 7 | 258.1 / 247.7 |

The checks compared search totals and ordered match keys, priorities and canonical IDs, dashboard role IDs and titles, top-level integer and boolean insight fields, preview counts and five unique review identities and statuses. A separate assertion checked replay state. These comparisons do not certify full report equality. The 500-row analytics and replay medians increased by less than one millisecond each. At 10,000 rows, single-reader search and preview improved by roughly a quarter, but four concurrent searches still took about 14.5 seconds. The extra search statements are visible in the table. Do not remove ownership checks to save time.

### Instrumented passes

Each line is an extra pass outside the warm sample. Times in milliseconds are inclusive and overlap. Checkout wraps the SQLAlchemy pool acquisition, including any wait. Verify measures membership verification. Assess records policy evaluation. Projection records the ranking path on preview and opportunity projection on dashboard. A zero for a missing stage means no recorded call.

| Rows | Build | Case | Checkout | Verify | Assess | Inspect | Projection |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 500 | control | preview | 0.020 | 0.8 | 71.0 | 40.7 | 204.6 |
| 500 | current | preview | 0.018 | 0.7 | 59.6 | 37.0 | 137.4 |
| 500 | control | dashboard | 0.014 | 0.2 | 0.0 | 0.0 | 47.1 |
| 500 | current | dashboard | 0.017 | 0.1 | 0.0 | 0.0 | 45.2 |
| 10000 | control | preview | 0.015 | 0.8 | 1620.3 | 145.3 | 4619.7 |
| 10000 | current | preview | 0.019 | 0.9 | 1330.2 | 134.8 | 3394.6 |
| 10000 | control | dashboard | 0.023 | 0.2 | 0.0 | 0.0 | 1010.0 |
| 10000 | current | dashboard | 0.015 | 0.1 | 0.0 | 0.0 | 974.0 |

The earlier CPU profile repeatedly rebuilt identity aliases and recomputed skill matches. Ranking now derives the stable identity once and caches repeated skill checks within that single request. A separate 10,000-role CPU check reduced calls from about 3.50 million to 1.95 million. The remaining large-catalog cost is concentrated in ranking and policy projection. Manual execution still uses 243 statements for the five reviews. Keep all evidence and locks. Before a pilot, agree on latency and memory targets on the intended hardware and repeat with the intended membership source. No operational performance target was approved or changed.
