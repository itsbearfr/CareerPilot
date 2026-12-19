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

## Phase 3B paired measurements

The first tables above preserve the original Phase 3A checkpoint. To control
for changes in machine load, the preserved build from 81965d6 and the updated
build were also measured consecutively with the same preview, workload,
browser version, unthrottled settings, warm-up and ten fresh contexts per size.
Compare the new run to this replay. The original elapsed times differed
substantially even for the same build.

| Median | Desktop 3A replay | Desktop 3B | Mobile 3A replay | Mobile 3B |
| --- | ---: | ---: | ---: | ---: |
| First contentful paint, ms | 108 | 86 | 72 | 64 |
| Three recommendations, ms | 124.55 | 120.85 | 112.35 | 109.70 |
| Including ribbon, ms | 237.10 | 215.25 | 225.00 | 187.60 |
| Save, ms | 30.20 | 34.30 | 26.15 | 27.50 |
| Filter, ms | 22.75 | 26.55 | 22.65 | 20.00 |
| JS heap, MiB | 5.83 | 5.04 | 5.87 | 4.53 |
| Initial layout shift score | 0.02262 | 0.02262 | 0 | 0 |
| Requests initially / through search | 4 / 6 | 4 / 6 | 4 / 6 | 4 / 6 |

The full view appeared 21.85 ms earlier on desktop and 37.40 ms earlier
on mobile. Median save took 4.10 ms longer on desktop and 1.35 ms longer
on mobile. Desktop filtering took 3.80 ms longer. The interaction ranges
overlap. For example, desktop saves ranged from 25.6 to 39.4 ms before and
23 to 38.7 ms after. These small samples include frame scheduling. The
existing desktop layout shift remains. Native Canvas and GPU memory were
outside the heap metric.

| Production asset measure, bytes | 3A | 3B | Increase |
| --- | ---: | ---: | ---: |
| All files, raw | 404,865 | 427,459 | 22,594 |
| All files, independently gzipped | 140,919 | 148,250 | 7,331 |
| Initial JS, encoded | 73,554 | 77,593 | 4,039 |
| Initial JS, transferred | 74,154 | 78,193 | 4,039 |

The adapter and UI additions grew initial transferred JavaScript by 5.45%.
There are no new dependencies. The benchmark still measures synthetic data
with zero API requests. Reproduce with the same script and the corresponding
build on 127.0.0.1 port 4184.

### Connected API measurements

A separate authenticated Chromium session used loopback FastAPI, PostgreSQL
17.12 with disposable test durability settings, a confirmed test profile,
12 synthetic listings, three events and a review draft. After one warm-up,
ten sequential cycles timed browser fetch through JSON parsing. SQLAlchemy
before_cursor_execute counted statements on the application engine without
logging SQL or parameters. The search filtered remote engineering listings.
Each save was paired with removal of that same bookmark.

| Request | Median ms | Range ms | SQL statements per call |
| --- | ---: | ---: | ---: |
| Overview | 15.65 | 10.5–20.1 | 9 |
| Search | 14.85 | 10.5–17.5 | 8 |
| Save | 16.50 | 10.9–17.5 | 10 |
| Unsave | 16.15 | 11.0–17.5 | 10 |

These times exclude rendering and search input debounce. Phase 3A had no
equivalent connected path. Large catalogues, high concurrency, durable writes
and production networks remain unmeasured. Local evidence is under
private/phase3b in replay.json, performance.json and api.json.
