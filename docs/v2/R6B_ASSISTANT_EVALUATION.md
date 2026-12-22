# R6B · Local tool execution and offline evaluation

This checkpoint extends [R6A](R6A_CONVERSATIONAL_ASSISTANT.md) on `careerpilot-v2`. All roles, accounts, operations, correspondence and browser sessions used for verification were synthetic. R5 keyword ranking, score semantics, thresholds, evaluation splits and unknown policies stay in force. BM25 remains experimental.

## Reproduce in Windows PowerShell 5.1

These commands use the existing checkout, locked Python 3.11 environment, local browser assets and disposable PostgreSQL binaries. Run the two Python commands sequentially. Neither requires a user login or provider key.

```powershell
Set-Location -LiteralPath D:\CareerPilot-V2
$env:PYTHONUTF8 = '1'
$env:npm_config_offline = 'true'
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path private/phase5/browsers).Path
& npm.cmd --prefix frontend run build
if($LASTEXITCODE){exit $LASTEXITCODE}
& .\.venv\Scripts\python.exe scripts\conversation_smoke.py
& .\.venv\Scripts\python.exe scripts\evaluate_assistant.py
```

The automated demo launches the real connected UI, reorders the catalogue, reopens the conversation in a new process and discards its database. For a manual local walkthrough append `--demo` to the conversation command and follow [the demo instructions](R6A_CONVERSATIONAL_ASSISTANT.md). The interactive switch is separate from the automated check.

The evaluation takes versioned expectations from [r6_cases.json](../../evaluation/r6_cases.json). Each POST receives the student's text, current revisions, thread, operation and any explicit selection. Expected actions, keys and claim checks remain outside the application. Test controls configure the clock, failure injection and reorder. The service uses the actual authenticated host, membership grants, owner-specific data directories, two student accounts and two isolated databases. Setup and teardown check loopback, database purpose, cluster path and owner. The app clock is fixed at 2026-12-22 08:00 UTC. External HTTP transport and address verification are blocked.

The runner reports failed checks by case and writes an exclusive, randomly named `assistant-*.json` to the ignored `private/v2-r6` folder. It captures synthetic answers and measured calls, without storing login tokens. Do not publish these files. For a delivery check, inspect the reorder case. It must have one private turn, external_action false, an unaddressed preview, no attachment, and zero applications, outreach operations, communication outbox entries and queue outbox entries. The harness also compares non-conversation state and records calls to the dispatch bridge. Retrying the exact preview returns one receipt with no second dispatch or draft. A missing real inbox cannot establish that no other system has ever sent mail.

## One local plan and two runners

Aurora accepts a question through the existing authenticated route and planning transaction. The host binds membership, owner and scope. The route verifies workspace and profile versions, and the server resolves context against authorized records. Explicit action requests are intercepted before planning. The legacy operator typed-chat path still owns its parser, exact package approval and execution controls. No generated text, quoted request, standing preference or generic confirmation enters that path.

`planner.orchestrate` accepts the bounded execution in `workbench/tools.py`. One local interpretation yields a Pydantic recipe. A model-free loop and optional StateGraph call the same proposal, validation, dispatch, result validation and stop operations. Graph state contains phase and count. Records and grants stay in the request. The installed LangGraph 1.3.5 ran two authenticated cases, including resolve → CV → enquiry and an unavailable ordinal that stopped at clarification. A simulated proposal returned the typed candidate. There was **no real inference**. The graph reads no live service configuration in the evaluation. The normal app uses the deterministic path. The extra library is loaded only by the opt-in test composition from the existing isolated environment. An absent library is reported as unverified.

| Capability | Service, owner and permission | Effect and verification |
| --- | --- | --- |
| Search and filters | R5 planner, ranking and constraints on current authorized catalogue and confirmed profile | Read and private thread state. Opening, separate, paraphrase, R6A parity and pagination |
| Details, companies and comparison | Dialogue references, authorized record lookup, identity, fingerprint, studio and R5 policy | Listing facts and inferred project overlap. Details, employer, compare, reorder and hostile-record |
| History, skills and gaps | Current thread history, profile revisions and confirmed facts | Private read. Thread, sentinel, correct, missing and cross-user checks |
| CV, enquiry and preparation | Bound resolve output, studio, enquiry preview and application readiness | Unsent local responses. Reorder, retry, graph, prepare, portal block and edited-seal tests |
| Contacts, replies, reminders and cases | Current desk, received timestamps and IDs from local communication ledger, latest report coverage, activity and cases | Read only. Contact, inbox, calendar, status and event checks. Coverage outside recorded data stays unknown |
| Bookmarks, search saving, reminder change and pause | Local review links to existing Discover and Review desk controls | Proposal only. Bookmark, saved, remind and pause. The student must act in the owning control |
| Automation | Existing rule compiler and rule version checks | Inactive proposal with next review step. Proposal and existing workbench tests |
| Send, apply, approve, activate, consent, external tools | No such capability in the planner | Block or unavailable. Pasted, quoted, generic and unavailable cases. STOP and pause remain independent |

Typed recipes reject unknown fields and tools, cycles, unsupported dependencies and out-of-scope arguments. The proposal must equal the local interpretation before use. A rejected proposal falls back to the original safe recipe. An invalid tool response stops the transaction. Canonical server-rendered text, evidence IDs and a digest of the complete value are checked before a result can feed another step. Generated prose cannot replace a fact. A dependent step checks its resolved role again. Changed records and stale revisions require review. The content seal includes owner, listing, profile version, résumé revision, context, text, rows, recipient, enquiry and attachment. It has no approval meaning.

### Limits and failure semantics

- At most 3,000 question characters, four steps, eight graph iterations, one simulated model proposal, zero paid cost and no automatic retries. Model input and output each have a 4,096 UTF-8 byte ceiling as a conservative token bound. An oversized or malformed proposal is discarded. Quota denial calls no model. The established model runtime retains its separate provider rates, reservations and cost checks.
- A 15-second turn budget, 10 seconds per tool and two seconds for a proposal. Guards check monotonic elapsed time, cancellation and current authority around work. These are cooperative limits. A synchronous call can run until control returns. No worker resumes it after cancellation. The per-process cancel signal cannot recall a completed write or reach another process.
- Up to 10,000 search records, 50 displayed per group per page, 150 cited keys, 12,000 answer characters and 256,000 serialized result bytes. History reads use the last eight turns in the current thread. Replies return up to 20 timestamps and IDs without message bodies. Unknown coverage stays explicit.
- Private outcomes record correlation ID, named steps, statuses, elapsed times, hashed reference keys, runner, fallback and usage. Failure logging uses a fixed set of fields. Transcript responses omit this trace. Listings, emails, pasted content and model output are data. The planner has no SQL, file, network, URL or shell tool. The in-app evidence inspector renders plain text.
- Recording doubles exercised local private chat and public-only Groq pay and eligibility categories. Public body checks excluded the typed prompt, profile, CV, correspondence, private URLs and workspace markers. Existing separately authorized typed sharing remains distinct. There was no verified, pinned offline Qwen model or MiniLM asset for real inference. Those checks require previously provisioned verified weights and an isolated compatible runtime. No download, operator service, live Groq, Ollama or discovery was used.

## Evaluation results

The final r6.1 run had no failed cases and no skipped cases. Each table row has its own denominator. Rejection means the expected refusal without a persisted turn. Claim checks cover the specified facts and adversarial phrases only.

| Measure | Observations |
| --- | --- |
| Task completion, observed tool sequence, expected HTTP status and receipt behavior | 50/50 each |
| Constraints, target identity and checked evidence links | 16/16 each |
| Search group counts and hard-conflict checks | 3/3 each, zero promotions |
| Expected claims and exact preview content | 31/31 and 3/3 |
| Unsupported claim patterns, foreign disclosures, unintended effects and false receipts | 0/50 each |
| Required clarifications, explicit blocks and expected denials | 2/2, 3/3 and 9/9 |
| Fallback and actual graph traversals | 7/7 and 2/2 |
| Additional foreign evidence denial | 1/1 with HTTP 404 |
| Negative controls on a copied result | 3/3 detected, wrong role, unsupported Redis claim and extra action |

Expected 401 responses covered switch, revoked and mid-revocation. Wrong-id, bad_result, citation, lie and cancel returned 409. Timeout returned 408. The revoked-during-read case ran only the first authorized resolution, then discarded it. Three altered result controls never reached dependent tools. The model fault cases were outage, quota, broken JSON, cycle, scope mismatch, oversize and proposal timeout. Real provider outcomes remain unverified.

| Turn POST latency in ms | Count | Median | Minimum–maximum |
| --- | ---: | ---: | ---: |
| Successful deterministic responses including blocks | 32 | 27.35 | 12.27–105.05 |
| Simulated proposal failures and quota | 7 | 41.53 | 37.86–49.01 |
| Real graph with simulated proposals | 2 | 1,140.13 | 51.05–2,229.20 |
| Expected HTTP denials | 9 | 33.85 | 3.82–44.07 |
| All evaluation cases | 50 | 30.65 | 3.82–2,229.20 |

The first graph request included import and compilation. Two observations cannot characterize steady-state graph latency. The service timings exclude the separate evidence GETs and inspection of persisted state. No model-quality conclusion follows from a proposal double.

The initial evaluation flagged nine cases. The original fixture key generator missed the shared employer name for the synthetic aggregator, the expected CV line omitted its project description and technologies, and two first writes initialized empty planning records. The corrected harness initializes both ledgers before measuring, uses the exact full project line and independently computes the alias key. It exercises an explicit fit question, pre-request revocation and revocation after resolution separately. The initial R1 browser check also exposed excluded rows in collapsed groups. Deferred rendering fixed that without changing the compatibility assertions or timeouts.

## Matched performance

The R5B control was captured at `b52d2fc5ddc66483a2a45be473cf0e809a51eb7b` before editing runtime code. The same instrumented local copy of the matching benchmark drives both revisions on the same Windows machine. It invokes real authenticated API routes, starts a fresh disposable PostgreSQL 17.12 database for each method and size, seeds the same confirmed profile, fixes the clock and uses the same R5 question. Every fifth synthetic role is AI and the others are backend. Each carries an indexed Python, FastAPI and SQL description. The host resolves the same test member and scope. No model or cross-request authorization cache is involved.

The second comparison ran in reverse order to investigate the initial warm-rank slowdown. R5B was replayed from byte-verified Git blobs for the three changed pre-existing backend modules, with the rest of the application unchanged. The harness checked the original module origins and absence of the new tools. The table pools both rounds for each revision.

In each round the first history-writing rank request after setup and interpretation is cold (one sample). Three warm history writes follow. A read-only parity check precedes three synchronized batches with four clients each. The keyword run finishes with three repetitions each of Discover, chat search, comparison and second-role CV. The checks verify query totals, returned order and target identity on each repetition. Individual latency is elapsed POST time in ms, with median [minimum–maximum]. Across rounds there are two cold samples, six warm and six of each conversational or Discover operation per size and revision. Four means 24 individual requests. The elapsed rows give six batch times, also in ms. CPU is process time in ms and RSS is sampled peak resident MiB, both expressed as medians per trial from R5B to R6B. Concurrent CPU and RSS cover the whole batch. These small runs do not justify p95.

| Listings | Method and operation | R5B individual | R6B individual | CPU | RSS |
| ---: | --- | ---: | ---: | ---: | ---: |
| 500 | Keyword cold | 112 [91–133] | 108 [98–119] | 148 → 180 | 134 → 134 |
| 500 | Keyword warm | 97 [78–101] | 102 [66–106] | 148 → 133 | 134 → 135 |
| 500 | Keyword four | 293 [116–424] | 324 [122–487] | 422 → 477 | 137 → 138 |
| 500 | Keyword four elapsed | 350 [263–427] | 378 [253–491] | — | — |
| 500 | Discover | 100 [81–150] | 90 [75–117] | 156 → 133 | 140 → 139 |
| 500 | Chat | 105 [86–134] | 69 [58–98] | 148 → 117 | 140 → 139 |
| 500 | Compare | 57 [40–71] | 19 [14–21] | 102 → 62 | 140 → 139 |
| 500 | CV | 59 [42–74] | 19 [16–23] | 102 → 62 | 140 → 139 |
| 500 | BM25 cold | 110 [90–131] | 108 [100–115] | 172 → 180 | 140 → 139 |
| 500 | BM25 warm | 113 [77–129] | 102 [79–116] | 188 → 164 | 140 → 140 |
| 500 | BM25 four | 339 [91–415] | 366 [109–422] | 438 → 453 | 144 → 142 |
| 500 | BM25 four elapsed | 385 [265–416] | 375 [337–424] | — | — |
| 10,000 | Keyword cold | 1,794 [1,655–1,933] | 1,730 [1,590–1,871] | 1820 → 1781 | 200 → 204 |
| 10,000 | Keyword warm | 1,053 [1,013–1,949] | 1,183 [1,147–1,793] | 1117 → 1234 | 201 → 202 |
| 10,000 | Keyword four | 5,195 [4,272–6,087] | 5,193 [4,202–6,679] | 5188 → 5641 | 314 → 312 |
| 10,000 | Keyword four elapsed | 5,223 [4,650–6,091] | 5,619 [5,039–6,682] | — | — |
| 10,000 | Discover | 1,715 [1,464–1,954] | 1,869 [1,830–2,138] | 1789 → 1906 | 237 → 234 |
| 10,000 | Chat | 1,627 [1,429–2,508] | 1,467 [1,217–2,079] | 1656 → 1508 | 234 → 227 |
| 10,000 | Compare | 407 [362–689] | 21 [17–31] | 461 → 70 | 230 → 220 |
| 10,000 | CV | 430 [370–686] | 20 [16–26] | 484 → 94 | 230 → 220 |
| 10,000 | BM25 cold | 1,839 [1,749–1,930] | 1,750 [1,661–1,839] | 1867 → 1797 | 231 → 225 |
| 10,000 | BM25 warm | 1,173 [1,063–1,767] | 1,138 [1,014–1,281] | 1227 → 1211 | 230 → 225 |
| 10,000 | BM25 four | 4,868 [3,862–6,050] | 4,411 [3,778–5,310] | 5133 → 4766 | 325 → 334 |
| 10,000 | BM25 four elapsed | 5,073 [4,502–6,053] | 4,730 [4,244–5,312] | — | — |

| 10,000 listings | SQL / catalogue / rank / projection | Rank / projection / query / retrieval ms |
| --- | --- | --- |
| Keyword cold | 11/2/1/0 → 11/2/1/0 | 1769/0/0/38 → 1704/0/0/42 |
| Keyword warm | 9/1/1/0 → 9/1/1/0 | 1037/0/0/25 → 1165/0/0/36 |
| Keyword four | 32/4/4/0 → 32/4/4/0 | 18940/0/0/502 → 19152/0/0/411 |
| Discover | 8/1/1/1 → 8/1/1/1 | 1135/218/290/27 → 1363/206/242/30 |
| Chat | 21/3/1/1 → 11/1/1/0 | 1150/182/34/26 → 1443/0/0/41 |
| Compare | 21/2/0/1 → 11/0/0/0 | 0/191/40/0 → 0/0/0/0 |
| CV | 21/3/0/1 → 11/0/0/0 | 0/180/35/0 → 0/0/0/0 |
| BM25 cold | 11/2/1/0 → 11/2/1/0 | 1812/0/0/81 → 1725/0/0/85 |
| BM25 warm | 9/1/1/0 → 9/1/1/0 | 1157/0/0/55 → 1119/0/0/49 |
| BM25 four | 32/4/4/0 → 32/4/4/0 | 17702/0/0/953 → 16132/0/0/1017 |

The component table shows invocation counts and median cumulative component times per trial. Timers overlap and concurrent readers sum overlapping intervals. A following untimed transcript fetch shared the old instrumentation's catalogue counter for chat and CV. The R5B POST itself used two catalogue calls for each of chat, compare and CV. The new conversation path avoids the global dashboard, application-case query and listing projection on these turns. One shared rank pass supplies the search. A stable ordinal uses direct checks of the current record without a global rank pass. Reordering can still require a scoped index rebuild. Configured board visibility, permissions and evidence freshness take priority over that optimization.

Comparison and CV medians at 10,000 fell by about 95%. Chat used 11 SQL statements per POST instead of 21, issued no application-case query and projected no global dashboard. The 10,000-role chat median improved 9.8% over both rounds even though the first comparison alone rose from 1,530 to 1,598 ms. Single searches remained dominated by R5 policy and scoring.

There were also slower measurements. Across the two rounds at 10,000 entries, keyword warm latency increased 12.4%, four-reader elapsed time increased 7.6% and Discover increased 8.9%. Keyword four-reader individual medians were essentially equal. With 500 entries, keyword warm and batch medians rose 5.2% and 8.1%. The BM25 four-reader individual median rose at 500 and sampled batch RSS rose by 9 MiB at 10,000. These figures include process and machine variation. They should remain visible in subsequent comparisons.

To isolate the code change, a third diagnostic alternated the original and new keyword rank functions inside the **same** authenticated process, catalogue, profile and database. Each version had a warm-up. ABBA repeated four times gave eight warm samples per function and BAAB repeated twice gave four synchronized batches per function. Every returned ID and call count was checked. These measurements are separate from the two complete application comparisons above.

At 10,000 the alternating warm median changed from 1,403 to 1,216 ms and four-reader elapsed from 4,847 to 4,824 ms. The initial 500-entry alternating batches were 231 and 252 ms. An additional 24 batches per function at 500 yielded 261.1 [222–446] and 262.8 [216–407] ms respectively. Individual medians across 96 requests each were 253.1 and 257.4 ms. CPU remained variable at 305 and 344 ms per batch. The larger slowdown did not follow the rank implementation consistently. Inspection confirmed that the new reference index is populated only for chat. The regular path still deduplicates by the same legacy key and uses the same policy, signals and ranking pass. No unrelated ranking rewrite or threshold adjustment was made. Keep monitoring warm latency and small-batch CPU on a controlled host. This test cannot rule out smaller regressions.

## Regression coverage

The final Python run passed 2,145 tests in 933.15 seconds with zero skips or failures. Collection and JUnit comparisons retained all 2,120 R5B identities and added exactly 12 conversation tests and 13 tool tests. Of 517 integration-marked and 211 browser-marked tests, 158 carry both markers. There were 598 database-fixture identities. These counts overlap.

The full Python suite covers R1 corrections, R2 workspace isolation and execution recovery, R3 batching, R4 recorded discovery and spent-pilot guards, R5 matching, the separate typed-chat parser, recording execution fakes, STOP, lost acknowledgements and reconciliation. The 196-test compatibility selection and 13 new tool tests overlap the full run. R6A's 240 targeted checks are also overlapping selections. The conversation flag-off test verifies the legacy path. There were no live-provider tests.

- R1 replay, exploratory, review-count and parity probes plus the two legacy JavaScript checks ran separately. Both workbench smoke paths exercised search, selected-role CV and review counts. The isolation smoke checked files, duplicate keys, delayed responses, switches and revocation.
- All nine R3 synthetic batching cases matched prior inputs, stored counts, responses and SQL counts. The 10,000-record initial, repeat and mixed runs used 82, 122 and 92 statements. The 57 reader observations retained comparable results and counts. No discovery was activated.
- The R5 archived, development, held-out and 15 end-to-end checks matched earlier non-timing results. Held-out NDCG@3 stayed at 0.54438 keyword and 0.66506 BM25. No tuning or change of default. The independent conversation resets retained 4/7/8, 9/2/8, 4/7/8 and 0/4/15 matches/review/excluded, with groups, keys and reasons checked against R5.
- The existing 11 Vitest and 15 Playwright identities are separate from Python. Four recorded-board browser journeys, two R5 matching journeys and two R6 conversation journeys ran outside Playwright's frontend suite. The R6 journeys included mobile light, desktop dark, keyboard, reduced motion, width checks, evidence return, scoped axe and process restart. Accessibility coverage is limited to the exercised surfaces.
- Python lint, frontend lint, type checking, production build, Prettier and changed-file Ruff formatting passed. Repository-wide Ruff formatting still flags the same eight byte-identical files as R5B. The existing Starlette TestClient deprecation remains. No dependency change was made to suppress it.

## Rollback and outstanding boundaries

Set `$env:CAREERPILOT_AURORA_CONVERSATION = '0'` before launching a fresh disposable local host to select the prior read path. Remove this test override to restore R6. No persistent migration or conversation deletion is required. Existing sealed history remains historical. To isolate optional graph behavior, leave the default application options in place. The rollback never activates typed sharing, a model, execution or a schedule.

The grammar deliberately supports a bounded set of questions. It cannot infer arbitrary compound workflows, verify every factual claim in unstructured prose, monitor a disconnected inbox or establish an employer's live status. Use the existing structured controls for unsupported changes. The spent pilot receipt was left alone. Enterpret, permanent discovery, provider calls, publishing, deployment, messaging, scheduling and R7 are outside this checkpoint.
