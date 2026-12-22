# R5B · Ranking evaluation and release evidence

**Keep the production keyword composite.** BM25 deserves a larger independent evaluation. Its improvement at three did not translate to better precision at two or recall at ten. Real MiniLM and cross-encoder inference remain pending. Every recommendation still requires independent review.

## Methods and boundaries

R5A checkpoint `c4650e44e01ef97f32ca9ba81227a2a9a8bb4420` established the [matching contract](R5A_MATCHING_CONTRACT.md). These checks use authored fixtures, a fixed matching clock (22 December 2026 at 08:00 UTC), disposable PostgreSQL 17 and local Python 3.11. No pilot records, operational database, provider traffic, messaging or scheduler were involved.

- **Production keyword** runs workbench.ranking.rank with the default retrieval field. Add distinct matching tokens, the supported required-skill fraction if known, preferred-term hits and the existing freshness and deadline bonuses. Production BM25 replaces lexical overlap with BM25 using k1 1.2 and b 0.75. Retrieval-only rows below isolate the first stage. Plain workspace browse and legacy alignment retain separate ordering.
- **Admission first.** Only matches reach retrieval. A score is consumed only for a match. Review and excluded items remain inspectable with zero retrieval contribution. Decisions govern the final group before pagination. Canonical identity and the historical key resolve ties. Changing the retrieval method cannot confer readiness or application permission.
- **Model selector.** Both CAREERPILOT_LOCAL_MINILM=1 and an existing local manifest are required. minilm uses CPU sentence vectors. hybrid preserves the earlier optional formula of 0.8 times normalized query overlap plus 0.2 times cosine. Treat this as a compatibility experiment. The new rrf option combines two rankings of the same admitted pool using 30.5/(60 + BM25 rank) + 30.5/(60 + MiniLM rank). Ranks start at one with canonical tie order. This scales a double first to one without mixing raw units. Standard bonuses follow. There is no startup download.
- **Reranking.** rerank_k defaults to zero. Only a trusted in-process adapter may score the first 1–20 matches before pagination. A separate score orders just those rows. The API accepts no loader, path or weights. Without an adapter or on malformed output the order stays intact and metadata states why. No approved cross-encoder model, source, tokenizer, checksum or inference contract is present. Doubles verified bounds, invalid outputs and isolation of hard conflicts.
- **Failure handling.** The legacy direct helper retains its historical input and error contract. Product retrieval uses up to 10,000 admitted listings of 20,000 characters each, batches of 64 with internal groups of 16 and 256 tokenizer positions. Oversize inputs, unavailable assets, disabled inference and invalid or nonfinite outputs fall back to keyword with a reason. The admission boundary remains in effect.
- **Cache.** The existing locked encoder retains at most 10,240 vectors in process-wide least-recently-used order. Keys include verified ownership, model revision, policy, text digest and input type. Query keys additionally include profile version. Query and profile changes can reuse unchanged listing vectors. The cache stores no raw queries, ranked responses, CVs or training labels. The existing operator has a single local scope. Membership is rechecked around inference. Restart after an approved asset replacement. Different workspaces compete for capacity.
- **Cache evidence.** The real cache with simulated inference recorded two initial misses, then two hits and no further misses for identical inputs. Changes to profile revision, query and listing text each added one miss. Owner, model revision and policy changes each added two. A reduced capacity stayed at 20 after overflow. Real vector preparation, hit rate under concurrent inference, memory and latency remain unavailable. Lexical paths create no vector cache.

## Three distinct sources of evidence

### Original historical comparison

The archived report and cases stayed byte-for-byte unchanged. The old runner filters with supplied eligibility labels and writes a constant zero for hard promotions. It cannot test current admission. The new original track recomputed metrics from the three stored ID orders and independently replayed the old keyword algorithm. Across six held-out queries and 30 pairs the figures agreed to four decimals.

| Historical method | NDCG@3 | P@2 | Current verification |
|---|---:|---:|---|
| Original keyword | 0.8935 | 0.8333 | Ranking replay and metric check |
| Original MiniLM | 0.8935 | 0.8333 | Archived order only |
| Original 80/20 blend | 0.8395 | 0.6667 | Archived order only |

### Admission through the authenticated service

The evaluator creates a confirmed synthetic profile and 19 jobs, interprets the student request and posts a read-only search with page limit 50. Expected memberships and reason states are separate from search inputs. All jobs reach the service. Results are compared as sets. All 15 requests matched membership, evidence codes and uncertainty states. Each policy ran against keyword, BM25 and three requested model modes that fell back to keyword. A second missing-asset check repeats these inputs and adds no independent cases.

| Unknown setting | Matches | Review | Excluded | Hard promotions | False exclusions |
|---|---:|---:|---:|---:|---:|
| Review | 4 | 7 | 8 | 0/8 | 0/4 |
| Include | 11 | 0 | 8 | 0/8 | 0/11 |
| Exclude | 4 | 0 | 15 | 0/8 | 0/4 |

Denominators are per request. Across all requests the totals are 0/120 known conflicts and 0/95 expected admissions, including deliberate repetition. A copied-output negative control exchanged the US-conflicted role and the exact threshold role. It detected one promotion, one false exclusion and both wrong memberships. Production logic stayed unchanged.

Examples include a passing ₹25,000/month offer, pay.below_minimum at ₹24,999, pay.incomparable for annual or one-time pay and pay.overlapping_range for ₹23,000–27,000. Remote with no region remains country/missing. An explicit US restriction conflicts. A role with confirmed Python and SQL lists Redis as unconfirmed. Similar aggregator and employer records retain separate sources and manual review.

### Ranking only

Guide r5.1 for [the case set](../../evaluation/r5_cases.json) uses 3 for central work, 2 for relevant support or transferable work, 1 for peripheral or ambiguous duties and 0 for unrelated work including misleading keyword collisions. These judgments are author-created and synthetic. No independent reviewer or employer outcomes are represented. Each query sets preferred terms and a corresponding synthetic skill list. All 12 jobs in its pool are judged. Grades never enter eligibility, indexing, query construction, ranking or tie keys. A missing or unjudged ID fails the comparison. Methods see identical listings.

Two development queries (24 pairs in mapping and product design) preceded the held-out run. Six held-out queries cover 72 judgments on five pools with 60 distinct listings. Both language preferences share a pool and are correlated. Related templates stay within one split. Existing weights were retained. Methods, weights, limit 50, threshold 2, evaluator and fixtures were frozen by digest before opening held-out metrics. Case file SHA-256 `bd9c41deb703c4ecbb39a6b183af35b9429112f7a6a248667b7ed0bd3bb6fd72`.

Metrics are macro means over queries. Discounted gain uses (2^grade − 1)/log2(position + 1) relative to the graded ideal. Precision divides relevant hits by k. Recall divides by all jobs graded at least 2. Undefined recall and zero-ideal NDCG are omitted, as is precision on pools shorter than k. None were omitted here. Raw top-ten retrieval recall is reported separately from final recall. Both methods score the full eligible pool. The service track above supplies conflict counts.

| Split and method | NDCG@3 | P@2 | NDCG@10 | P@10 | R@10 | Retrieval R@10 |
|---|---:|---:|---:|---:|---:|---:|
| Dev keyword only | .6173 | .50 | .7663 | .5500 | .9167 | .9167 |
| Dev production keyword | .6480 | .75 | .8086 | .5500 | .9167 | .9167 |
| Dev BM25 only | .6173 | .50 | .7617 | .5500 | .9167 | .9167 |
| Dev production BM25 | .6480 | .75 | .8073 | .5500 | .9167 | .9167 |
| Held keyword only | .4538 | .50 | .6754 | .5333 | .8393 | .8393 |
| Held production keyword | .5444 | .50 | .7287 | .5333 | .8393 | .8393 |
| Held BM25 only | .6651 | .50 | .7627 | .5333 | .8393 | .8393 |
| Held production BM25 | .6651 | .50 | .7722 | .5333 | .8393 | .8393 |

| Held query | Keyword only @3 | Default @3 | BM25 only @3 | Production BM25 @3 | Default → BM25 NDCG@10 | R@10, all |
|---|---:|---:|---:|---:|---:|---:|
| Backend | .704 | .704 | .704 | .704 | .772 → .767 | .857 |
| Vision | .469 | .469 | .469 | .469 | .743 → .742 | .857 |
| Platform | .397 | .570 | .704 | .704 | .744 → .756 | .714 |
| Mobile | .531 | .704 | .704 | .704 | .866 → .857 | 1.000 |
| Language | .296 | .397 | .531 | .531 | .616 → .635 | .857 |
| Language data | .326 | .423 | .879 | .879 | .632 → .877 | .750 |

Each method had one relevant result in the first two on each held query. A course-promotion listing full of backend terms ranked second, ahead of relevant equivalent work in Flask. Three of six production comparisons lost ground at ten. The largest gain comes from a preference change on a reused pool. Results are inconclusive. Obtain a broader blind judgment set with independent reviewers before any default decision.

## Authenticated search performance

The matching harness runs the production endpoint through a loopback-owned ASGI test client. It seeds the same confirmed profile on a fresh database per method and size, with deterministic, distinct descriptions. The API reads a synthetic in-memory catalogue and a PostgreSQL workspace. Timings include request handling, authentication, database work and JSON decoding. They exclude browser rendering, transport over the internet, ingestion and test provisioning.

Cold is one first ranking request per fresh workspace, including its initial history write. The interpreter, database and application were already initialized. Warm is the median of three repeats with history enabled. Rank includes retrieval. CPU is process time and peak memory is sampled Python working set in MiB, including the interpreter and test clients, excluding separate PostgreSQL processes. RSS can include earlier allocations. Neither lexical method cached vectors. No embedding preparation happened. The test suite finished before this series. Small samples do not support p95 estimates.

Single read is a separate stateless request. Four readers start together against the same workspace using remember false in independent repeatable-read snapshots. Their elapsed time includes the executor. SQL is total statement count per operation. A single Discover request per size checks the first eight IDs against production ranking. It projects once and invokes the projected query twice to filter the pool and to slice the result. Component times are nested where applicable.

| Rows | Method | Cold ms | Warm ms | Cold / warm rank ms | Cold / warm retrieval ms | Cold / warm SQL | Warm CPU ms | Peak MiB |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 500 | keyword | 104.4 | 68.7 | 78.6 / 52.2 | 2.2 / 2.0 | 11 / 9 | 125.0 | 133.7 |
| 500 | bm25 | 113.3 | 114.5 | 86.6 / 95.7 | 4.3 / 4.8 | 11 / 9 | 171.9 | 137.9 |
| 5,000 | keyword | 973.5 | 727.3 | 947.3 / 710.6 | 22.2 / 12.7 | 11 / 9 | 765.6 | 170.1 |
| 5,000 | bm25 | 865.3 | 658.3 | 842.4 / 643.9 | 26.9 / 29.2 | 11 / 9 | 718.8 | 182.3 |
| 10,000 | keyword | 1882.8 | 1616.9 | 1860.3 / 1595.7 | 44.8 / 42.7 | 11 / 9 | 1625.0 | 218.2 |
| 10,000 | bm25 | 2147.8 | 1418.7 | 2118.8 / 1400.7 | 90.8 / 57.3 | 11 / 9 | 1515.6 | 236.4 |

| Rows | Method | Single read ms | Four readers, median per request ms | Per request min–max ms | Four elapsed ms | Single / four SQL | Four peak MiB |
|---:|---|---:|---:|---:|---:|---:|---:|
| 500 | keyword | 95.4 | 394.2 | 140.8–401.3 | 403.8 | 8 / 32 | 135.4 |
| 500 | bm25 | 125.7 | 248.9 | 78.7–252.0 | 253.4 | 8 / 32 | 139.5 |
| 5,000 | keyword | 708.5 | 2577.7 | 1753.7–2579.7 | 2581.6 | 8 / 32 | 205.8 |
| 5,000 | bm25 | 649.6 | 2721.2 | 1697.7–2723.8 | 2726.5 | 8 / 32 | 227.3 |
| 10,000 | keyword | 1505.7 | 5387.6 | 4961.6–5391.3 | 5392.2 | 8 / 32 | 307.6 |
| 10,000 | bm25 | 1750.2 | 7906.2 | 6725.8–7932.7 | 7935.1 | 8 / 32 | 334.7 |

| Rows | Discover request ms | Catalogue projection ms | First / second projected query ms | Rank ms | SQL | Peak MiB |
|---:|---:|---:|---:|---:|---:|---:|
| 500 | 110.5 | 10.6 | 10.2 / 0.3 | 69.7 | 8 | 135.6 |
| 5,000 | 1423.4 | 128.6 | 210.9 / 0.3 | 1025.0 | 8 | 186.8 |
| 10,000 | 1722.9 | 213.1 | 214.0 / 0.6 | 1232.5 | 8 | 249.7 |

Avoid treating one CPU-heavy query as four-reader elapsed time. The short 12-job held-out production ranks had median times of 1.78 ms for keyword and 1.31 ms for BM25 across six queries, with no HTTP. On the 19-job end-to-end cases, medians across three unknown policies were 37.0 and 34.7 ms respectively. Requested minilm, hybrid and rrf took 34.5, 31.9 and 35.1 ms as **keyword fallbacks only**.

Prioritize reusing normalized text and canonical identities within a request, measuring selective evidence construction after admission, and reducing the two passes over projected Discover rows. Preserve stable tie keys, review reasons, owner boundaries and legacy status filters when testing those changes. Benchmark on an idle host with larger samples before setting a latency target. The lexical retrieval component alone does not justify a vector database.

## Local reproduction and prerequisites

Use Windows PowerShell in D:\CareerPilot-V2 with the already locked environment, bundled PostgreSQL 17 and existing browser files. The interactive command opens the installed Chrome in a new disposable context with only the synthetic workspace. Close the tab to clean up. The automated journeys used headless Chromium. No manual Chrome session was launched for verification.

```powershell
Set-Location -LiteralPath D:\CareerPilot-V2
$env:PYTHONUTF8 = '1'
$env:npm_config_offline = 'true'
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path private/phase5/browsers).Path
& npm.cmd --prefix frontend run build
& .\.venv\Scripts\python.exe scripts\matching_smoke.py
& .\.venv\Scripts\python.exe scripts\matching_smoke.py --demo
```

In Discover, open Personalised search, review the parsed fields, give the search a name and check matches. Preview the inactive rule. Expand two roles to compare, add feedback and undo it. Reload to restore the saved criteria. In the local assistant run the student question, “Compare the first two” and “Prepare a CV for the second”. All examples are synthetic.

Run the following from the same directory. The original track never invokes the reporting main function of evaluate_intelligence.py. These commands write only private diagnostics, with separate files per track and benchmark size. Repeating a track replaces its private output. The two historical files stay unchanged.

```powershell
& .\.venv\Scripts\python.exe scripts\evaluate_ranking.py --track original
& .\.venv\Scripts\python.exe scripts\evaluate_ranking.py --track development
& .\.venv\Scripts\python.exe scripts\evaluate_ranking.py --track end-to-end
& .\.venv\Scripts\python.exe scripts\evaluate_ranking.py --track held_out
& .\.venv\Scripts\python.exe scripts\benchmark_matching.py
```

### Separate external decision required

Local packages were present at numpy 2.3.5, onnxruntime 1.23.2 and tokenizers 0.22.1. Missing under private/models/minilm are manifest.json, tokenizer.json, config.json, 1_Pooling/config.json, README.md and onnx/model_quint8_avx2.onnx. No installation or model download occurred.

If separately approved, review the pinned repository sentence-transformers/all-MiniLM-L6-v2 on Hugging Face, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. The existing scripts/download_embedding_model.py requests the five source files at that revision and generates the local manifest. Its HTTPS host allowlist, disabled environment proxies, six request iterations per file, 30-second timeout, 32 MiB per file and 180-second streaming budget must remain in effect. Retain the graph pin `b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21`. Check all recorded digests before inference. Only the graph has an independent hard-coded checksum. Keep assets private. Do not supply a user profile or any production data.

For a separately approved complete local installation, rerun these offline commands. The model switch is process-local. Any fallback or missing assets leave model verification pending. A cross-encoder needs its own approval, model identification, integrity pins and adapter validation.

```powershell
& .\.venv\Scripts\python.exe scripts\evaluate_ranking.py --track development --models
& .\.venv\Scripts\python.exe scripts\evaluate_ranking.py --track end-to-end --models
& .\.venv\Scripts\python.exe scripts\evaluate_ranking.py --track held_out --models
& .\.venv\Scripts\python.exe scripts\benchmark_matching.py --models
```

## Ingestion, source and regression controls

For the R3 guard, all nine combinations of 500, 5,000 and 10,000 synthetic inputs with initial, repeat and mixed updates matched the earlier R4A input, record count, jobs, response and run digests and SQL counts. At 10,000 the three cases used 82, 122 and 92 calls respectively. Recorded R4A board tests covered four connected journeys at 1440 and 390 pixels, dark and light themes, scoped axe, stale reads, delayed rendering, membership, restart, bookmarks and notification replay. Recorded refresh to visible ranged from 0.241 to 0.280 seconds. The 10,000-row ingestion and unchanged replay took 3.800 and 3.868 seconds with 79 and 99 calls. These synthetic timings do not describe live feeds.

The unchanged R3 reader script also measures direct ranking of its older corpus. These medians in milliseconds compare three runs per cell with earlier local R4A diagnostics. Runs were on a shared Windows host with different background load. A regression is visible even though timings cannot isolate a single cause.

| Rows | Keyword R4A → R5 | BM25 R4A → R5 | Workspace overview R4A → R5 | Four overlapping overview reads, elapsed R4A → R5 |
|---:|---:|---:|---:|---:|
| 500 | 36.2 → 49.3 | 37.0 → 58.8 | 41.5 → 19.3 | 131.0 → 94.3 |
| 5,000 | 348.8 → 740.8 | 344.1 → 739.2 | 207.2 → 212.5 | 956.2 → 973.2 |
| 10,000 | 781.6 → 972.9 | 853.9 → 1231.0 | 430.9 → 331.8 | 1824.7 → 1480.1 |

In a separate cProfile pass over 10,000 synthetic roles with three skill facts, 3.764 seconds of instrumented time included 1.589 in eligibility assessment and 1.021 in identity construction. Repeated matching and canonical URL processing are material. Nested component times overlap. Raw retrieval over already prepared text was much cheaper. For 500, 5,000 and 10,000, keyword first calls were 1.86, 26.16 and 38.52 ms with medians of 2.52, 24.73 and 43.14 ms for five subsequent runs. Corresponding BM25 first calls were 4.97, 43.16 and 88.54 ms and subsequent medians were 4.40, 45.53 and 70.00 ms. These isolated samples overlapped regression work.

### User-facing checks

In the same authenticated workspace the full 19-job set produced identical IDs through raw Discover, structured ranking, saved restore, the assistant and inactive rule preview. The main question and a required-Python variant each returned four. Including unknown pay alone returned nine across two Discover pages with two records still held for non-pay evidence. A ₹55,000 minimum gave zero matches. All previews had zero sends. The checks also covered content changes, selection after reordering, profile revisions, membership revocation and workspace isolation.

Frontend lint, Prettier, type check, build, 11 Vitest tests and 15 existing Playwright scenarios passed with identities checked. Additional connected runs passed for both operator demo variants, the multi-session isolation smoke, the four recorded-board journeys and two R5 evidence journeys. The latter checked 1440 dark and 390 light, keyboard entry, scoped axe, page width, comparison, feedback undo, saved-search reload, preview and chat CV preview. Both legacy Node checks, recorded-board startup and the four R1 probe scripts covering the five original defects passed. These overlap other coverage and are separate from test counts.

Ruff lint passed for backend and scripts. All 14 R5 Python files passed formatting. Repository-wide Ruff formatting still reports eight unchanged files, confirmed byte-identical to the starting checkpoint. They are product.py, local_tailoring.py, repositories/planning.py, test_local_qwen.py, test_opportunity_api.py, test_v2_baseline.py, scripts/v2_baseline.py and scripts/v2_performance.py. These unrelated files were left alone.

An additional headless check verified evidence labels, 1024/768/480/360-pixel widths, opt-in unknown pay, BM25 paging in both directions, zero results, deletion confirmed after reload and navigation to profile preferences. The first auxiliary locator used the entire HTML label on a select. Using the accessible combobox name resolved that test-only timeout.

### Full regression identity check

A host interruption ended the initial full run at 78%. Its partial output is excluded. The subsequent complete run on a fresh marked database passed 2,120 tests in 811.18 seconds with zero skips, failures or errors. There was one Starlette test-client deprecation warning. Collection and executed XML identities matched all 2,064 original tests. The 56 additions consist of 43 matching and 13 retrieval cases. The 263 R5A and 104 R5B targeted checks overlap this total.

Original coverage includes 27 R1 correctness cases, 10 R2 ownership, 29 R2 recovery, 18 R3 ingestion, 21 R4A boards and all 62 R4B synthetic checks. No spent pilot operation or live source was rerun. For reproduction use the marked local cluster procedure in [Regression baseline](REGRESSION_BASELINE.md) and the complete backend/tests selection. Run the locked frontend lint, format:check, typecheck, build, test and test:e2e package commands. No paid service, provider response or live execution can be inferred from these checks.

The R5A publication audit covered 614 files. R5B adds six allowlisted files. The release gate checks exact staged bytes, the manifest, the original evaluation inputs and report, and the hashes and untracked state of the 18 private audit documents. No artifacts or model files are included.
