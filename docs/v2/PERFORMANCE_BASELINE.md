# Performance baseline — synthetic local fixtures

Application baseline: `d1ea084b6347c0fa12b77b518a29bb863c726258`.
The opt-in harness is `scripts/v2_performance.py`, launched only through
`scripts/v2_baseline.py performance` after its disposable endpoint/owner/purpose checks.
No application instrumentation, dependency change or production traffic was introduced.

## Methodology

- Fixed semantic clock: `2026-12-17T10:00:00+00:00`; shared fixture
  `backend/tests/fixtures/v2_baseline.json` and existing `applications.fixtures.scenario`.
- 500 fictional provider rows and catalogue entries, `.invalid` URLs, generated company/ID
  suffixes, approved synthetic matching facts and a short generated DOCX. No private data.
- `perf_counter` wall time, explicit warmups, median and nearest-rank p95. Most operations
  have 30 samples, matching 100, extraction 10, discovery updates/concurrency/browser 5,
  first insert 1. Small-sample p95 is the sample maximum, not a stable tail estimate.
- SQLAlchemy `before_cursor_execute` counts statements on the measured engine. Counts
  exclude DB-internal queries, other connections/processes and network protocol overhead.
- TestClient API timings include in-process ASGI/client overhead. Browser and concurrent
  requests use a temporary loopback Uvicorn server. Concurrency is 16 product reads with
  eight threads; its time is the batch duration, not individual request p95.
- Chromium allows only the temporary origin, blocks service workers/external requests,
  checks desktop 1440×1000 and mobile 390×844, and records browser errors/overflow.
- Chat measures deterministic help with providers disabled, including existing database
  reads/history persistence. This is not LLM token generation latency.
- Discovery uses an in-memory adapter returning 500 rows; it measures the real transaction,
  upsert and run-audit path without internet/network-provider latency.
- Résumé processing measures the real bounded DOCX extraction child, including startup;
  export typography, OCR and large PDF performance are not measured.
- Memory measures peak traced Python allocations for one product projection. Process RSS,
  Chromium/PostgreSQL memory and model residency are not included.

The test suite is not run concurrently with these measurements. They are workstation
observations, not production SLAs or capacity guarantees. Existing unrelated host services
and OS scheduling can add variance. No historical performance number is relabeled as new.

## Observed measurements

Measured on Windows build 26300, AMD64, 16 logical CPUs, Python 3.11.8,
PostgreSQL 17.12 in Docker, Chromium 159.0.8154.6 / Playwright 1.65.3.
The DOCX is 36670 bytes. Exact CPU model was not available through the
restricted host metadata interface; no hardware-normalized comparison is claimed.

| Operation | Samples / warmups | p50 ms | p95 ms | SQL statements per sample |
| --- | ---: | ---: | ---: | ---: |
| Discovery: first insert, 500 jobs | 1 / 0 | 1665.860 | 1665.860 | 1002 |
| Discovery: repeat update, 500 jobs | 5 / 1 | 2472.381 | 2527.957 | 1502 |
| Product projection, 500 listings | 30 / 3 | 80.503 | 186.777 | 0 |
| Chat opportunity search, 500 listings | 30 / 3 | 74.221 | 115.084 | 0 |
| Reviewed internship matching, one role | 100 / 10 | 0.026 | 0.041 | 0 |
| DOCX extraction with child startup | 10 / 1 | 647.608 | 714.519 | 0 |
| GET /jobs, 200 rows (TestClient) | 30 / 3 | 16.056 | 18.586 | 1 |
| GET /api/product, 500 listings (TestClient) | 30 / 3 | 131.957 | 263.748 | 11 |
| Chat help, provider disabled | 30 / 3 | 19.856 | 24.501 | 7 |
| 16 loopback product requests, 8 workers (batch) | 5 / 1 | 2300.830 | 2761.150 | 176 |
| Workspace full load + search, desktop | 5 / 1 | 314.181 | 344.067 | 21 |
| Workspace full load + search, mobile | 5 / 1 | 293.472 | 315.457 | 21 |

Peak traced Python allocation for the 500-row projection: **1,253,472 bytes** (1.195 MiB).
Derived observed rates: first ingestion 300.1 jobs/s;
repeat updates 202.2 jobs/s; concurrent batch 6.95 product reads/s
using batch median. These include local persistence/processing only and are not remote-source
throughput guarantees.

All benchmark HTTP responses passed their status assertions. Full browser loads verified
500 results, eight visible cards per page and at least 11 SQL statements; actual total
was 21 per sample. Both widths had zero horizontal overflow, no JavaScript errors and
zero external browser requests. Synthetic workspace screenshots and the existing independent
executor desktop/mobile screenshots were visually inspected. They remain ignored/private;
these checks do not establish comprehensive accessibility or mobile coverage.

The first benchmark harness attempt accidentally timed same-document fragment navigation
with zero SQL. Those browser values were rejected. The harness now navigates through
`about:blank`, waits for the alert response and rendered result count, and asserts database
work occurred. **Every number in this table comes from the complete corrected rerun.**

The query counts provide a concrete optimization target: 1,002 statements for a 500-row
insert and 1,502 for a repeat update (row writes plus duplicate-review reads). Product reads
use 11 statements and hold the existing planning lock during projection. Phase 1 should
first preserve contracts; later performance work can measure batching, pagination and
shorter read transactions without changing authority or uncertain-outcome behavior.


## Reproduce

Follow [the disposable setup](REGRESSION_BASELINE.md), then run:

```powershell
.venv\Scripts\python.exe scripts/v2_baseline.py performance
```

The command resets only the verified disposable public/planning fixture tables and writes
`private/phase0/performance.json`. It does not produce a live-service benchmark, contact
an employer, call Gmail, query a paid model or activate a schedule. Compare future phases
using the same fixture scale, hardware, versions, sample counts and provider mode.

## R3 local discovery measurements

The [R3 ingestion report](R3_INGESTION_REPORT.md) preserves a separate R2B comparison with three trials per size and workload. At 10,000 existing synthetic jobs, median complete discovery time fell from 84.286 s to 2.146 s. Statement count fell from 30,002 to 122. Median sampled Python process peak rose from 130.8 to 136.8 MiB. The report includes individual samples, workspace-routed reader controls, parity checks, rollback and reproduction commands. The historical Phase 0 figures above remain unchanged.
