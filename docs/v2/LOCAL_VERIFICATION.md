# Local verification and remaining work

Branch `careerpilot-v2`. Starting tree `f2c968bc7bf883962906f09a4e3a021b6a6bf4fd`. The approved local run covered Phases 4 through 14 in order, including separate Phase 13 checkpoints. The older Phase 0 status note predates this checkout. Work is local only. No original operator tree, scheduled workflow, provider account or deployment was changed.

## Health and changes

The Phase 3 launch, search and dashboard tests were green before changes. Companies depended on vacancies, no reviewed independent company enquiry existed, missing pay or country data could be hard to interpret across callers, and the assistant did not keep a stable ordered result set for these new searches. The workbench adds local paths for each. A profile, a planning revision, an assisted application record and an external delivery receipt still have different ownership and meanings.

| Checkpoint | Implemented and exercised | Remaining before broader use |
|---|---|---|
| 4 · 9c8fca8 | Watchlist without openings, reviewed HTTPS metadata or JSON, alias merge and change notices, timeout and reopening logic. | Captures are supplied locally. No new URL dereferencing, authenticated feeds, live crawling or monitoring loop. Source labels and field evidence need independent verification. |
| 5 · 2d5dc7c | Strict filters, unknown and conflicting groups, lexical ranking, BM25, evidence, feedback and history. Later integration adds opt-in local vector and hybrid scores. | Cross-encoder reranking and real embedding comparisons unavailable. No vector database or automatic feedback training. No employer eligibility inference. |
| 6 · b51e2a1 | Scoped ordered follow-ups, compare, role drafts, combined CV preview, saved searches, company and reminder reads, rule proposals and local graph parity. | The parser distinguishes supported patterns. Free-form requests can need manual refinement. Pausing requires choosing the exact rule in the UI. No new model permissions or external tools. |
| 7 · 5189086 | Draft review, editing and holds, fingerprint invalidation, company duplicates, portal restrictions and cursor reconciliation. Later work adds watched-company enquiries. | This queue never executes. The monitoring contract uses test doubles. Real Gmail watch, Pub/Sub transport, device OAuth, live contact validation, recipient freshness and delivery reconciliation are unverified. |
| 8 · 77048ae | Confirmed facts, role-specific project ordering, selective drafts, restore and PDF, DOCX and LaTeX exports. | Selects and assembles evidence without free-form model rewriting. Links are text. Selected-repository and scoped object storage interfaces are mock-tested only. No external uploads. |
| 9 · a418476 | Durable inline inventory, leased claims, cancellation, safe retry bookkeeping, timeouts, uncertain holds and an in-memory Celery test. | Redis client constructed offline. No broker, worker service, image build or distributed fault test. The queues process inventory only. Automatic retries, continuous consumers and production job execution are unverified. |
| 10 · 9704f70 | Constrained prompt, visual editor, review-only schema, inactive save, versioned previews, pause, cancel and simulated occurrence deduplication. | No n8n webhook or external schedule activated. No authenticated production trigger path added. Some templates are informational previews. Missing company contact history deliberately holds drafts. |
| 11 · 5be6d22 | Explicit-offset dates, unresolved inbox, local ICS, interview questions, recorded activity windows and skill demand. Offline thread and calendar contracts use synthetic evidence. | No booking. External calendar synchronization and connected reply analytics need integration. Narrow date extraction. No live assessment assistance. |
| 12 · 80f816c | Historical evaluation preserved, offline comparator, labelled split validation, redacted health counts and manual-only regression workflow. | No hosted CI execution or telemetry. No Grafana dashboard, cross-encoder assets, independent human labels or real outcomes. |
| 13A · 3c5a4e9 | Revocable session and membership checks, read/write, document access, streams and task resolution in an isolated test adapter. | Added separately enabled PostgreSQL ownership rows in integration. No hosted identity provider, full tenant integration, or public SaaS readiness. |
| 13B · 68c0f07 | Manifest and in-memory ZIP test. Explicit URL or selected text preview and field-only assistance on a mock page. | No extension installation or browser permission change. Manual reviewed import. No automatic form submission. |
| 13C · 9193f37 | Disabled-by-default referrals with voluntary source, editable drafts and reminders, company matches and withdrawal. | Alias-based local matching only. No messaging. |
| 14 · local integration | Disposable launcher, browser smoke script, documentation, regressions and release hygiene. | See matrix below. A local checkpoint does not grant rollout approval. |

## Evidence matrix

These are different test selections. Do not add overlapping counts.

| Check | Result |
|---|---|
| Historical Phase 0 | 1,733 passed in 549.39 seconds. Earlier evidence only. |
| Historical Phase 3H | 1,874 passed in 705.24 seconds. Earlier evidence only. |
| Current pre-change health check | 153 focused Python passes, 11 Vitest passes, 15 Chromium passes. Frontend lint, type checking, formatting and build passed. |
| Per-phase Python selections | 4 through 12 respectively passed 15, 3, 17, 55, 8, 10, 12, 14 and 15 checks. 13A, 13B and 13C each passed one focused check. |
| Integrated Python | 1,892 passed in 1,516.66 seconds, zero skipped, failures or errors. All 1,733 Phase 0 and 1,874 Phase 3H identities retained. Five tests were added after collection. The final collection of 1,897 IDs equals the union of this run and the 60 focused cases, checked by ID. There was no single 1,897-case run. Suite wall time was longer than the historical run, with overlap from other local checks and no controlled attribution. |
| Latest focused integration | 60 passed across the workbench, candidate profiles, Aurora host, connected and Phase 3 contracts. The five additional workbench cases were covered here. The installed FastAPI test client reports an existing Starlette deprecation warning. |
| Frontend regression | 11 Vitest and 15 Chromium scenarios passed on the final tested build. Lint, type checking, Prettier, Vite production build and the legacy Node rendering check passed. |
| Connected browser | The repeatable synthetic journey passed twice, once with referrals enabled and once without them. The separate screenshot walkthrough also passed import, review, selection restore, download, simulation, pause and calendar capture. |
| Optional libraries | Isolated PyPI packages only. One local LangGraph equivalence check, Celery eager message and Redis client construction. No external requests in the guarded browser walkthrough. |
| Release | Audit-only review checked 586 allowlisted files. No findings or missing linked documents. No archive, push or publication. |

The initial assistant fixture lacked its required nullable profile version. Corrected the fixture. An initial frontend run failed the closed-panel request assertion because two unsolicited history reads fired. History now loads when the panel opens. Four browser global lint errors and one formatting issue were corrected. The test assertions remain enabled.

The 500-listing synthetic browser run measured 108.2 ms for overview and 97.2 ms for search during parallel tests versus the historic Phase 3H samples of 82.3 and 77.8 ms. SQL counts stayed at 10 and 8 respectively. Two isolated five-sample repeats varied from 84.3 to 95.7 ms for overview and 84.3 to 103.1 ms for search. A separate controlled comparison loaded the Phase 3H API modules and then the current ones using the same frontend build, warm-up and 20 measured calls per endpoint on fresh synthetic databases. Overview medians were 78.05 versus 80.10 ms (+2.05 ms, +2.6%). Search was 72.90 versus 72.65 ms (-0.25 ms). No extra SQL statements appeared. One sequential comparison does not establish a persistent slowdown.. The production entry JS rose from 221.35 to 221.60 kB (79.63 to 79.73 kB gzip). The lazy desk adds 20.70 kB JS (6.79 kB gzip) and 0.87 kB CSS on its route. Browser widths included 1440, 1152, 960, 720, 390 and 320 pixels. Narrow viewports exercise layout, not native browser zoom or every assistive technology.

## Ranking benchmark

The offline command and environment are in [the local guide](LOCAL_WORKBENCH.md). Version 2 reads evaluation/intelligence_cases.json. The historical report is docs/intelligence_evaluation.json. Both retain six held-out queries and 30 labelled pairs. Two development cases add eight pairs. The historic keyword and MiniLM NDCG@3 values were both 0.8935 and the 80/20 blend was 0.8395. The MiniLM manifest and weights are absent from this checkout. They were not downloaded.

| Fresh held-out run | NDCG@3 | NDCG@10 | P@2 | P@10 | R@10 | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Keyword | 0.8935 | 0.8935 | 0.8333 | 0.5000 | 1.0000 | 0.0614 | 0.0878 |
| BM25 | 0.8804 | 0.8804 | 0.8333 | 0.5000 | 1.0000 | 0.2347 | 0.5076 |

Use grades 0 for unrelated, 1 for weak overlap, 2 for useful fit and 3 for strongest fit. Eligibility is a separate gate. Reviewers should assign explicit group IDs to near duplicates before splitting. For independent cases pass `--reviewed FILE` with each case tagged reviewed and jobs tagged by group. Never mix private records into the synthetic benchmark. Relevance starts at grade 2. Precision divides by retrieved size up to k. Recall is omitted if undefined. The small lists contain fewer than ten eligible jobs. The two methods had unique text fraction 1 and zero provider calls. The 0 hard conflicts and 0 false exclusions reflect the harness applying supplied eligibility labels, not a measurement of a classifier. Timings measure local scoring only. Use `offline_weight` only as a private opt-in offline experiment with at least 100 explicit timestamped labels, two classes in training and a strict temporal 80/20 split. No weight is installed. The evidence does not justify changing defaults.

## External steps requiring separate decisions

1. Before live discovery, review per-source permissions, redirects, terms, quotas, timeout policy and actual coverage. Configure a verified contact history source before trusting lookback filters.
2. Independently approve any model assets, installation, container builds, broker or cloud resources, external storage, provider accounts, scopes, callbacks, CI permissions or extension installation. Keep all private data out of public research.
3. Verify account isolation across persistent stores before any hosted rollout. Exercise real broker recovery in a dedicated test environment. Keep the existing executor as the only owner of campaign actions. Hold uncertain outcomes for manual reconciliation.
4. Rehearse restore, migration and per-feature rollback with a private backup. Review the release allowlist and authorise any rollout separately. Nothing here enables schedules, contact, submission or production traffic.
