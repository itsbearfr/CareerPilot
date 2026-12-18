# Phase 2A performance investigation

The Phase 1 workspace loads product data and runs two server queries in this journey,
one for the initial page and one for Python. That multiplies the cost of a projection.
Each projection was opening, decoding and scanning the same portal evidence 500 times.
The overview also held the planning transaction and advisory lock through projection.
The query kept a connection until after copying the entire page again via asdict.

## Measurements

The historical Docker medians and tails are in [Phase 1](PHASE_1_PERFORMANCE.md).
Phase 0 and 1 desktop medians were 314 and 532 ms, mobile 293 and 616 ms, product
132 and 128 ms, chat search 74 and 84 ms and the 16-request batch 2301 and 3104 ms.
The host ran more slowly during the native Windows measurements. Treat those historical
numbers as goals. The following four runs form the controlled comparison.

On 2026-12-18 the unchanged baseline runner and original 500 synthetic rows ran twice
at 29d9107 and twice after the patch. Each pair used a new isolated PostgreSQL 17.12
loopback cluster on Windows build 26300, 16 logical CPUs, Python 3.11.8, Chromium
159.0.8154.6, Playwright 1.65.3, the same locked packages, clock, warmups and inputs.
Docker was offline. No other suite ran during measurement. Scheduling, antivirus and
host load are uncontrolled. Each time cell gives median / nearest-rank p95 in ms.
Separate columns show run-to-run variability. Small samples make p95 the maximum.
SQL counts were constant. The concurrent unit is a batch of 16 with eight workers.

| Operation | Samples / warmups | Before 1 | Before 2 | After 1 | After 2 | SQL |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Insert 500 | 1 / 0 | 3201.2 / 3201.2 | 2793.7 / 2793.7 | 3306.3 / 3306.3 | 3124.2 / 3124.2 | 1002 |
| Update 500 | 5 / 1 | 3328.8 / 3872.1 | 2954.8 / 2976.2 | 4404.0 / 4801.2 | 4749.8 / 4982.8 | 1502 |
| Projection | 30 / 3 | 193.6 / 309.2 | 189.7 / 251.9 | 31.9 / 39.8 | 36.8 / 50.8 | 0 |
| Chat search | 30 / 3 | 202.1 / 241.0 | 200.2 / 232.2 | 59.4 / 67.1 | 70.5 / 85.1 | 0 |
| Match one role | 100 / 10 | 0.077 / 0.092 | 0.076 / 0.083 | 0.123 / 0.194 | 0.151 / 0.245 | 0 |
| DOCX | 10 / 1 | 1496.7 / 1566.4 | 1489.3 / 1799.4 | 2085.8 / 2144.0 | 1987.5 / 2499.3 | 0 |
| Jobs API | 30 / 3 | 25.9 / 33.9 | 19.1 / 24.6 | 28.5 / 30.6 | 25.1 / 27.4 | 1 |
| Product API | 30 / 3 | 303.2 / 394.9 | 318.0 / 497.4 | 179.3 / 290.8 | 92.3 / 181.9 | 11 |
| Chat help | 30 / 3 | 22.0 / 24.9 | 21.2 / 22.5 | 34.7 / 49.2 | 14.1 / 25.0 | 7 |
| 16 reads | 5 / 1 | 5331.8 / 5480.6 | 5287.0 / 5326.3 | 2237.8 / 3186.5 | 1976.5 / 2928.4 | 176 |
| Desktop | 5 / 1 | 1305.6 / 1363.5 | 1302.2 / 1340.4 | 600.6 / 1182.5 | 698.1 / 814.1 | 23 |
| Mobile | 5 / 1 | 1298.7 / 1359.1 | 1286.9 / 1307.1 | 702.5 / 815.0 | 657.3 / 741.6 | 23 |

Using the mean of each pair of medians for a descriptive comparison, desktop fell 50.2%,
mobile 47.4%, product 56.3%, chat search 67.7%, projection 82.1% and concurrent reads
60.3%. Both browser medians remain above historical Phase 0, with substantial desktop
tail variability. The product result also varies considerably. Peak traced projection
allocations fell from 1,251,395-1,252,065 to 1,227,040 bytes. Each run rendered 500
matches and eight cards with zero horizontal overflow, page errors, external browser
requests or provider calls.

Repeat discovery rose 45.7% despite identical SQL. That isolated benchmark runs before
projection and does not call the modified paths. DOCX, single-role matching and other
unmodified controls also varied. Host drift is plausible but unproven. Do not infer a
causal ingestion regression or claim production throughput from these observations.

## Changes and remaining costs

A separate 12-sample diagnostic with the same 500-row shape instrumented Path.read_text.
It counted 500 reads before and one after, with median projection 167.6 to 38.1 ms.
Before the patch, copying the input took 12.9 ms, copying plus policy evaluation 10.1 ms
and querying already projected data 4.8 ms in separate noisy trials. These independent
measurements are not additive. Serializing the projected list with standard JSON took
10.8 ms for 701,780 bytes and the eight-item result with asdict took 1.7 ms for
15,353 bytes. Sizes were unchanged. These are diagnostic encodings, not wire sizes.

* A synchronous projection now indexes the published routes by URL once. First match
  wins. Each hit gets independent nested data. Context reset in finally covers failures
  and nesting. Standalone reads and the next projection load fresh evidence, including
  file replacement and read errors. No cross-request result, permission or policy cache.
* The locked planning snapshot still captures the version and JSON together, plus the
  catalogue reference and existing status checks. Pure formatting runs outside that
  transaction. The query releases its session after taking the saved-state snapshot
  and serializes only identities via asdict. No change to writer locking or checks.
* The retained deep copy isolates mutable nested policy and evidence overlays. Each
  request re-evaluates current eligibility. No ranking changes. Client rendering uses
  the returned page directly. Alert synchronization may advance the shared version,
  so the app still waits for it before loading the snapshot. The portal status display,
  operations and chat each use their own inputs. Dropping these calls or returning
  only eight rows in the overview would break other views and historical clients.
* The benchmark measures navigation through rendering the filtered page, including
  loopback HTTP, parsing, DOM work and browser scheduling. It does not isolate paint
  or PostgreSQL lock wait. The reduction in lock scope is structural. Attributing the
  entire speedup to lock contention would be unjustified.
* Remaining costs include full overview serialization, repeated policy work between
  requests, shared state coordination, two paged query reads and row-wise discovery.
  Batch ingestion stays deferred. No Redis, Celery, execution change or provider call.
  Reverse the Phase 2A patch as a unit for rollback. No schema change.
