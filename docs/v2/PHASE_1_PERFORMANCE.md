# Phase 1 performance comparison

The 500-row benchmark measured a **3.3% lower median for a single product read** and
a **34.9% higher median for a batch of 16 reads**. Browser load and search took 218 ms
longer on desktop and 323 ms longer on mobile. Moving the filters to the server adds
two reads and two full catalogue projections to the journey. Search results, eight-card
pagination, browser errors and horizontal overflow were checked at both widths.

## Comparable measurements

The [Phase 0 baseline](PERFORMANCE_BASELINE.md) and the original raw evidence in ignored
`private/phase1/phase0-evidence` are preserved. The 2026-12-18 run used the same Windows
build 26300, AMD64, 16 logical CPUs, locked Python 3.11.8 environment, PostgreSQL 17.12 in a
memory-backed Docker container, FastAPI 0.165.0, SQLAlchemy 2.0.58, Chromium 159.0.8154.6
and Playwright 1.65.3. The 500 fictional listings, fixed semantic clock, 36,670-byte DOCX,
warmups, sample sizes and disabled providers matched. OS scheduling and other host activity
were uncontrolled. No test suite ran concurrently with the measurements.

Times are milliseconds. Positive changes mean slower operations. The table uses unrounded
ratios of the recorded millisecond values. SQL counts were constant across samples.
The p95 uses nearest rank and is the maximum for small samples. A single insert observation
has no independent tail estimate. The concurrent row measures a batch of 16 requests.

| Operation | Samples / warmups | Phase 0 p50 | Phase 1 p50 | Change | Phase 0 p95 | Phase 1 p95 | Change | SQL, before / after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First insert, 500 jobs | 1 / 0 | 1,665.860 | 1,530.359 | -8.1% | 1,665.860 | 1,530.359 | -8.1% | 1002 / 1002 |
| Repeat update, 500 jobs | 5 / 1 | 2,472.381 | 2,628.169 | +6.3% | 2,527.957 | 2,769.495 | +9.6% | 1502 / 1502 |
| Product projection, 500 listings | 30 / 3 | 80.503 | 67.888 | -15.7% | 186.777 | 175.351 | -6.1% | 0 / 0 |
| Chat search, 500 listings | 30 / 3 | 74.221 | 84.153 | +13.4% | 115.084 | 122.961 | +6.8% | 0 / 0 |
| Match, single reviewed role | 100 / 10 | 0.026 | 0.026 | +0.0% | 0.041 | 0.027 | -34.1% | 0 / 0 |
| DOCX extraction | 10 / 1 | 647.608 | 657.046 | +1.5% | 714.519 | 770.646 | +7.9% | 0 / 0 |
| GET /jobs, 200 rows | 30 / 3 | 16.056 | 10.126 | -36.9% | 18.586 | 12.768 | -31.3% | 1 / 1 |
| GET /api/product, 500 listings | 30 / 3 | 131.957 | 127.619 | -3.3% | 263.748 | 191.406 | -27.4% | 11 / 11 |
| Chat help, provider disabled | 30 / 3 | 19.856 | 18.344 | -7.6% | 24.501 | 20.243 | -17.4% | 7 / 7 |
| 16 product requests, 8 workers | 5 / 1 | 2,300.830 | 3,104.090 | +34.9% | 2,761.150 | 3,270.476 | +18.4% | 176 / 176 |
| Desktop load and search | 5 / 1 | 314.181 | 532.182 | +69.4% | 344.067 | 665.279 | +93.4% | 21 / 23 |
| Mobile load and search | 5 / 1 | 293.472 | 616.243 | +110.0% | 315.457 | 985.633 | +212.4% | 21 / 23 |

The 500-row projection's peak traced Python allocation went from 1,253,472 to 1,252,549
bytes (−0.07%). This excludes process RSS, the browser and PostgreSQL. Both browser widths
rendered the expected 500 matches and eight cards, with zero page errors, external browser
requests or horizontal overflow. The synthetic screenshots were reviewed locally. These
tests measure local fixture behavior only. They provide no live-provider capacity estimate.

## Browser load and search

The original browser filter used the existing array entirely in JavaScript. The updated
workspace uses an authenticated read for the initial page and another after typing. Both
requests project the 500 records and return one page. The first Phase 1 run used 35 SQL
statements. Alert synchronization advanced the planning version after the initial product
read, so the first search also needed a stale-version check and a complete snapshot reload.
Synchronizing alerts first removed that extra work. **23 statements remain**, compared with
21 in Phase 0. A genuinely concurrent change can still require one bounded snapshot refresh.
No mutation or external action is retried.

The first run measured desktop p50/p95 of 754.475/916.612 ms and mobile 1,030.747/1,198.671 ms.
It is retained in ignored `private/phase1/performance-initial.json`. A subsequent attempt
timed out when startup selected Chat after an early Discover click. No values from that
attempt entered the table. The successful run waited for initial rendering, then a successful
query response and completed rendering after typing. The final UI adjustment moved default
Chat selection before loading so early navigation also survives. It was checked separately
after these comparable timings. The browser harness measures the complete load and search
journey, including database work and loopback HTTP.

## Chat and concurrent reads

The initial chat search measured 183.035/251.780 ms. A diagnostic alternated the Phase 0
and Phase 1 chat functions 30 times each after three warmups against identical fixtures and
the same projection. Entire answers agreed. Legacy p50/p95 was 92.661/173.078 ms and
Phase 1 was 85.664/170.267 ms. The original large increase did not recur. The comparable
run still measured a 13.4% median increase against the historical baseline.

Profiling found 500 existing static route-file reads and parses per projection. Projection
accounted for about 0.13 of 0.16 profiled seconds on both chat paths. The shared query
portion took roughly 0.024 profiled seconds. Instrumentation affects these values.

A second diagnostic alternated the old and new product projections under the same API,
16 loopback requests and eight workers. One warmup and four measured batches per path
gave medians of 2,350.438 and 2,878.507 ms (+22.5%). All batches issued 176 statements and
returned successful HTTP responses. The concurrency regression reproduced in direction.
Its exact cause remains unresolved. The shared planning lock still covers projection and
route-file work. Measure lock wait and file I/O separately before changing either. Any
future optimization must preserve fresh route evidence and the existing execution checks.

## Reproduction

Use the guarded [disposable setup](REGRESSION_BASELINE.md) and the locked environment.
Run `scripts/v2_baseline.py performance` with the repository interpreter after the suite
finishes. Preserve each raw report separately because the runner writes to the same
ignored output directory. The comparison above uses `private/phase1/performance.json`.
The diagnostic probes and screenshots remain local and excluded from publication.
