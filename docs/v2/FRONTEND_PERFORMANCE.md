# Vue frontend performance baseline

## Workload

This is a separate Phase 3A client benchmark. [Phase 0](PERFORMANCE_BASELINE.md),
[Phase 1](PHASE_1_PERFORMANCE.md) and [Phase 2](PHASE_2_PERFORMANCE.md) cover
existing workloads including API, database and browser work. In particular the
earlier workspace search includes server projections. Aurora filters 500 fictional
opportunities entirely in memory. Comparing these timings as a backend speedup
or extrapolating them to a live deployment would be misleading.

Run `npm run build` and `npm run benchmark` inside frontend after following
the [setup guide](FRONTEND_ARCHITECTURE.md). The script starts Vite preview on
loopback, serves the production build, launches Chromium and closes both at exit.
The recorded run used Windows x64, Core i5-12500H, Node 24.14.1 and headless
Chromium 161.0.8219.4. Each size had one excluded warm-up and ten new contexts
with cold HTTP caches in the same browser process. The 390 × 844 context used
mobile layout and touch emulation. CPU and network were unthrottled.

## Production bytes

| Files | Raw bytes | Gzip bytes |
| --- | ---: | ---: |
| All JavaScript | 374,188 | 132,505 |
| CSS | 30,210 | 8,120 |
| HTML | 467 | 294 |
| Entire build | 404,865 | 140,919 |

Gzip columns sum independent Node gzipSync results. Initial scripts are the
201,265-byte entry and 3,122-byte catalogue. Browser Resource Timing recorded
73,554 encoded body bytes and **74,154 transferred bytes** for these scripts,
including Chromium's header allowance. The optional FastAPI host may use
different transfer encoding. Opening Discover loads two more script resources.
The 159,477-byte assistant chunk, panels and planner are deferred.

## Observed medians and ranges

Times are milliseconds. Parentheses give minimum and maximum across ten
measured visits. Counts were constant.

| Measure | 1440 × 900 | 390 × 844 |
| --- | ---: | ---: |
| First contentful paint | 238 (196–256) | 154 (144–172) |
| Dashboard with three recommendations | 283.45 (242–304.7) | 257.25 (230.8–271.5) |
| Full view including decorative ribbon | 419.2 (366.5–446.5) | 388.8 (350.7–411.4) |
| Save first recommendation | 48.25 (25–85.7) | 17.05 (12.7–24.5) |
| Filter 500 roles for Python | 35.75 (25.6–50.1) | 30.25 (21.8–37) |
| Used JS heap, MiB | 5.62 (5.56–5.89) | 5.61 (5.60–5.70) |
| Initial layout shift score | 0.02262 | 0 |
| Initial requests / total through search | 4 / 6 | 4 / 6 |
| API or external requests | 0 | 0 |

The dashboard and full-view observations start at navigation. The frame after
the expected DOM state serves as a paint proxy. Save and filter start in a
capture listener at the click or input event. The recorded state requires
the first bookmark to change, or 250 matches with the visible Python cards.
Only eight results are mounted per page. These interaction samples do not measure field INP. Event scheduling and display refresh affect the numbers.

Layout shift sums entries without recent input before the initial snapshot.
A nonzero desktop shift remains during loading. Used heap is a CDP Runtime
snapshot after rendering, excluding native canvas and process memory. Full
samples and asset sizes stay in ignored private/phase3a/performance.json.
The ribbon is produced in six finite batches after the initial paint. Work
stops on unmount. A shared read cache and indexed role text avoid repeated
requests and search-text construction. Recheck connected views independently
before drawing any production conclusions.
