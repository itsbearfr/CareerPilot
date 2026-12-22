# R8C · Private exports and exact attachment history

## How to reproduce

Use Windows PowerShell 5.1 from the verified project root with the installed Python 3.11 environment, built Aurora assets, disposable PostgreSQL runtime and cached Chromium. Run commands separately. The interactive window uses the installed Chrome with a fresh temporary profile. The checks use generated fictional inputs. No user document or provider configuration is needed.

```powershell
Set-Location -LiteralPath D:\CareerPilot-V2
$env:PYTHONUTF8 = '1'
$env:npm_config_offline = 'true'
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path private/phase5/browsers).Path
& .\.venv\Scripts\python.exe scripts/studio_smoke.py --demo --seconds 60
& .\.venv\Scripts\python.exe scripts/evaluate_studio.py
& .\.venv\Scripts\python.exe scripts/verify_studio.py
& .\.venv\Scripts\python.exe scripts/studio_smoke.py
& .\.venv\Scripts\python.exe scripts/studio_handoff.py
& .\.venv\Scripts\python.exe scripts/studio_smoke.py --rollback
```

The interactive demo starts after the evidence review with an ordinary unsent CV v2 enquiry and a prefilled search. Choose Ask assistant, ask “Compare the first two matches and explain which one fits my projects better.”, then “Prepare a CV for the second”. Choose Open in Résumé Studio, select a preset, start from the selected role, review changes, check the preview and save. Export the reviewed version. For a longer session the same launcher accepts up to 900 seconds. Close the window to discard the session. The smoke test without flags also exercises the earlier upload, correction and explicit confirmation steps on both desktop and phone.

The rollback probe sets CAREERPILOT_AURORA_STUDIO to 0 in a disposable process and verifies the manual Studio. For an existing local launcher use `$env:CAREERPILOT_AURORA_STUDIO = '0'` before starting it. Use `Remove-Item Env:CAREERPILOT_AURORA_STUDIO` to return to the default. This disables new evidence, tailoring and generation requests. Authorized history and content-checked downloads remain available on the review desk. No persistent migration, background task or external change is required.

The timed demo exited successfully with zero external attempts. Windows logged a local asyncio connection reset (10054) during browser shutdown. Both ports were released and no temporary ingestion directory remained.

## Representation and integrity

A saved version contains its immutable number and digest, role and listing fingerprint or private pasted description, profile head and revision, source IDs, reviewed choices in reading order and employer-visible blocks. Saving and publication rebuild permitted wording from confirmed facts. Publication locks the workspace and profile, validates again, checks the local base hash and records the A4 renderer version, typeface, original base, source binding, profile revision, role, preset and byte length and SHA-256 for each file. The preview and UTF-8 copy follow the same block sequence. The internal evidence ledger stays out of employer files and PDF link annotations. Literal user text remains visible, so review what you confirm.

A private temporary sibling is flushed before a non-replacing hard link publishes its complete bytes. Interrupted writes cannot create a visible manifest. An aborted database transaction can leave an unreferenced complete file. A retry verifies identical content. The post-commit read path never regenerates a missing or altered file. Concurrent requests converge on the same manifest. This depends on local hard-link support. Existing registries retain their size limits. The PDF is registered in the existing workspace document and résumé tables under its actual hash, without advancing the facts or choosing a base or attachment. DOCX, TeX and TXT are not outreach assets.

The optional S3-compatible client is injectable and disabled unless CAREERPILOT_STUDIO_PRIVATE_OBJECTS=1 in an explicitly configured process. The recording fake tested disabled access, private keys, scoped authorization, private ACL, conditional write, expiry and hash/length failure. No endpoint uploads automatically, creates public URLs or provisions credentials. Expiry denies adapter reads. Object deletion would require a separate provider retention policy. No real object-store interoperability claim is made.

## Format verification

| Surface | Evidence | Boundaries |
|---|---|---|
| Plain text | The synthetic 16- and 56-block fixtures matched exactly. Desktop and phone text downloads matched the selected preview after restart. | Soft PDF wraps are ignored during text comparison. |
| Direct PDF | ReportLab with Tahoma, 11 pt body, A4, no font shrinking. pypdf verified ordered non-whitespace text, visible links and exact URI destinations. Measured runs fit the content box without vertical overlap or blank pages. Inspected all three pages at 96 dpi using Poppler. | Long links can wrap within a word. Unsupported glyphs block publication with a correction prompt. |
| DOCX | python-docx reopened the native paragraphs in exact order, including hyperlinks. The archive was checked for unexpected external relationships, author/comments, hidden runs, instructions and macro entries. | No isolated offline Office renderer was available. Desktop Word is installed. I could not isolate its normal profile from accounts and networking here. Word pagination, line wrapping and visual layout remain unverified. |
| LaTeX | Trusted XeLaTeX source escapes text and encodes URI payloads separately. MiKTeX XeLaTeX 25.12 compiled both fixtures (one and two pages), with no missing characters or overfull boxes. The three rendered pages were inspected. PDF text after whitespace normalization and URI targets matched both originals. | Compiled only generated sources in a private directory, with a time limit, no interactive input and both package installation and shell escape disabled. Tectonic lacked the cached format. The exported source targets XeTeX and its PDF driver. |

Fixtures included accents, ₹, C++, C#, percentage signs, query strings, a long URL, a long heading, a literal input command and a literal shell command. These were text only. Initial XeLaTeX checks exposed a missing layout package and an Arial middle-dot mapping issue. The final template sets margins directly and selects a verified installed font. No downloads were needed. A missing-line PDF variant was detected for both fixtures. Real rendering was exercised only for the direct and XeLaTeX PDFs. No assumptions about ATS behavior follow from these results.

## Reading these results

On the desktop PDF and mobile DOCX runs each source yielded 8/8 expected proposals and locations, including the deliberate spelling error. Seven confirmations per source kept Redis unconfirmed. In the [paired evaluation](R8B_TAILORING.md) both the existing whole-fact comparator and Studio led with the expected project in 8/8 cases. Studio attributed 8/8 correctly and provided 16/16 expected rewrites. The evaluator admitted 0/120 unsupported claims and rejected 0/32 valid alternatives. All 8/8 Redis gaps were visible. Four additional held-back tests checked new names, misleading titles, explicit negation and unrelated source references. These small, constructed examples do not establish general accuracy.

Inspect secondary projects as well as the first recommendation. Exact skill matches can explain the first choice well, while an ordinary shared word such as “and” can give an extra project a weak reason to remain. Use Omit to remove a weak match. A proposal is separate from confirmation or an eligibility decision. The approval rules bound edits to the supported forms and depend on accurate student attestations.

## CV v2 and handoff

The application test used the actual application preparation, approval, history and transactional outbox services on disposable PostgreSQL. It never claimed a job. It created a sandbox package for the second registered original, then compared the entire package, approved digest, version, ordered history, queue and communication outbox counts, application attempts and original bytes after each later download and after base replacement. The four sandbox workflow events (create, evaluating, prepare, approve) existed before Studio export. Their queue entries stayed in the test database. No consumer ran. Both presets, repeated downloads, restoration, rollback and retrieval preserved that snapshot. History associates an event only with an exact retained package hash. An older event with just a version string and no matching retained package is insufficient to recover bytes.

The independent R7 rehearsal compared full attachment bytes, review revision, attachment record, binding, approved package and ledger counts. The PowerShell verification run recorded the following synthetic values. Package IDs vary between disposable fixtures.

| Field | Before | After |
|---|---|---|
| CV and review | v2, 1,476 bytes, revision 1 | v2, 1,476 bytes, revision 1 |
| Original document ID and SHA-256 | `780562527573783c08029c120153e183397a89deb1afa981fa442c19a0cfd976` | Identical bytes and digest |
| Bound package | `90deba97f0a69a6861e5f325674d7a9af19b5b111a5dba54eede2d6e4887c643` | Identical |
| Reservations / operations / external outbox / dispatch attempts / applications | 0 / 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 / 0 |

The separate editable review changed to revision 2 only on explicit replacement. Its prior attachment and package were retained. Saving the change removed approval and required fresh review. R7 checks retained the existing PDF-only rule. The test rejected an unknown hash, a DOCX hash and a deliberately altered original in an isolated copy. No latest-file fallback was used. Restoring an older version added a new version. A later base change kept history readable and put stale future use on hold. Ordinary sessions stayed draft-only. The dedicated R7 regression suite alone used simulated transport and monitoring outcomes.

The remaining negative controls covered wrong user, membership loss, buffered responses across a switch, unsupported characters, private reference patterns, altered bytes, stale binding, unknown version, interrupted file publication and duplicate concurrent requests. An interruption after the first file left no downloadable partial set. The retry succeeded and verified all downloaded byte hashes. Legacy applications without retained artifacts and external files are outside the evidence available to Studio.

## Offline regression map

All counts refer to the same local checkout after the last product edit. Targeted selections, benchmark runs, browser journeys and evaluator cases are not summed into the pytest total.

| Gate | Observed outcome |
|---|---|
| Python | 2,212 passed in 1,128.01 seconds. All 2,193 original R7C identities matched. The additions were 5 evidence, 6 tailoring and 8 export tests. No skips, failures, errors or outside attempts. One existing Starlette TestClient deprecation warning. The 547 integration and 211 browser labels overlap by 158. |
| Static checks | Ruff passed. All 18 touched Python files were formatted. The eight prior formatting findings remained byte-identical to R7C. |
| Frontend | Lint, format, Vue type checks and Vite build passed. 14 Vitest cases include the 13 original identities. Playwright matched all 15 original scenarios. |
| R1–R3 | Both Node checks, four private R1 probes, local workbench with and without referrals, membership switching and delayed responses, synthetic ingestion and concurrent readers passed. The first R1 attempt lacked sample.docx in the new private directory. Repeating with the original synthetic fixture passed. |
| R4–R5 | Four recorded R4 journeys with restart and 16 private captures. Two R5 connected journeys and original, development, end-to-end and held-out evaluation tracks. No downloaded model. |
| R6 | Two connected journeys, 50/50 assistant cases, 2/2 graph cases on the installed LangGraph 1.3.5, no live inference, skips or dispatches. |
| R7 | Two desktop and phone journeys in total, owner isolation, denied foreign PDF and legacy desk checks. The simulated execution and monitoring harness passed both policy paths, reply and opt-out holds, STOP, history gaps, expired cursor and acknowledgement race. Zero outside attempts. |
| R8 | Two ordinary connected journeys with two members, restart, cross-account denial, delayed prior response and revoked access. All 16 downloaded files (four formats × two versions × two widths) matched manifests and visible content. Studio browser checks included axe, keyboard, themes, overflow and equivalent desktop viewport resizing at 125%, 150% and 200%. Native browser zoom was not changed. The one-minute headed demo and isolated flag rollback used Windows PowerShell 5.1. |

All evidence is synthetic. Every connected test used disposable loopback PostgreSQL. No real board, mailbox, cloud, application, employer or scheduling activity was requested or observed. Simulated R7 operations are restricted to the existing rehearsal fixtures. The spent pilot and live activation settings were untouched. Test artifacts, timing samples and the pre/post audit hashes remain in ignored private storage. No real CV, operator material or screenshots are included in the release.

## Local timings

These are elapsed milliseconds, median (minimum–maximum). The paired measurements used the same seeded listings, authenticated requests, local Python 3.11 environment and harness before editing R7C and after the final R8 build. Each row contains three measured samples per build. Ranking used one cold request, three warm single queries, a read-only check and then three synchronized batches. “Four” is total elapsed time per batch of four authenticated readers. SQL counts are per request or whole batch. Memory is the largest sampled Python process working set in MiB, excluding PostgreSQL and child processes. Arrows indicate a changed value. The workstation did not have an isolated CPU.

The query was “Find remote AI or backend internships open to India for 2028 graduates paying at least ₹25,000 per month”. Compare and CV follow-ups selected the second key without ranking or loading the full catalogue. The lower rows use a separate 10,000-row catalogue for the original résumé endpoints. The first run of each operation was discarded. Extraction measures the bounded worker directly. Upload includes its own parsing. The manual PDF and review rows use the existing Studio and R7 services.

| Operation | R7C ms | R8 ms | Δ median | SQL | MiB |
|---|---|---|---|---|---|
| 500 keyword warm | 323.41 (304.63–330.61) | 122.5 (110.4–131.71) | -62.1% | 9 | 148 → 159 |
| 500 keyword four | 1091.24 (955.83–1225.15) | 279.15 (240.36–398.34) | -74.4% | 32 | 152 → 163 |
| 500 keyword compare | 73.78 (58.22–232.41) | 22.9 (19.36–34.14) | -69.0% | 11 | 152 → 163 |
| 500 keyword CV | 58.05 (56.9–68.12) | 24.28 (23.74–24.48) | -58.2% | 11 | 152 → 163 |
| 500 BM25 warm | 320.2 (309.2–338.45) | 97.31 (90.31–126.78) | -69.6% | 9 | 153 → 164 |
| 500 BM25 four | 1144.46 (970.51–1171.7) | 383.41 (299.32–393.54) | -66.5% | 32 | 158 → 167 |
| 10,000 keyword warm | 5398.94 (5211.69–5790.89) | 1746.78 (1516.42–1774.8) | -67.6% | 9 | 217 → 228 |
| 10,000 keyword four | 18349.89 (15617.04–22074.18) | 6312.07 (5905.36–7895.25) | -65.6% | 32 | 365 → 363 |
| 10,000 keyword compare | 58.34 (50.89–83.03) | 24.71 (18.37–24.84) | -57.6% | 11 | 229 → 257 |
| 10,000 keyword CV | 56.91 (55.51–71.39) | 23.66 (21.53–27.32) | -58.4% | 11 | 229 → 257 |
| 10,000 BM25 warm | 5280.97 (4881.99–5305.63) | 1671.92 (1502.59–1715.43) | -68.3% | 9 | 222 → 260 |
| 10,000 BM25 four | 20923.81 (20883.86–22788.67) | 6429.78 (5411.45–7597.14) | -69.3% | 32 | 368 → 354 |
| extract | 1343.03 (1272.74–1487.18) | 406.88 (398.44–422.48) | -69.7% | 0 | 171 → 183 |
| upload | 1615.66 (1498.67–1627.72) | 430.93 (389.06–459.25) | -73.3% | 26 | 171 → 183 |
| download | 45.25 (41.74–48.62) | 16.36 (13.46–16.81) | -63.8% | 1 | 171 → 183 |
| manual preview | 38.12 (28.26–38.55) | 10.92 (10.22–11.38) | -71.4% | 9 | 173 → 185 |
| manual PDF | 51.83 (49.41–62.66) | 16.1 (14.5–17.82) | -68.9% | 9 | 173 → 185 |
| review | 225.94 (211.47–245.26) | 42.28 (41.99–42.63) | -81.3% | 9 | 173 → 184 |

The new workflow ran four iterations against a 10,000-listing fixture, discarding the first iteration. Inspect measures staging a PDF including extraction. Selection is an in-process candidate sort from confirmed facts, with no separate memory sample. Open includes the first lookup near the end of the catalogue. Reopen, export and download ran with guards against full catalogue and ranking calls. Export includes all four formats and persistence. The review opened the exact registered PDF using the R7 endpoint.

| R8 operation | ms | SQL | MiB |
|---|---|---|---|
| extraction worker | 406.85 (404.81–419.41) | 0 | 183 |
| inspect | 410.95 (402.26–480.59) | 4 | 183 |
| selection | 0.23 (0.14–0.28) | 0 | n/a |
| open | 52.87 (46.82–59.29) | 11 | 183 |
| reopen | 15.6 (15.11–19.96) | 11 | 183 |
| export | 75.32 (58.15–84.91) | 14 | 188 |
| download | 6.43 (5.79–6.65) | 1 | 183 |
| review | 49.09 (48.39–58.47) | 9 | 183 |

### Repeated comparisons

The original before/after results above reflect a large change in machine performance. The same R7C warm keyword measurement later fell from 5.399 seconds to 1.175 seconds. To check this, a second series ran R7C → R8 → R8 → R7C on the 10,000-listing fixture with no concurrent test suites. Each entry below has six samples per build. R7C loaded the differing application modules directly from a private copy of local Git blobs. Each run used a fresh process and database.

| Operation | R7C ms | R8 ms | Δ median | MiB R7C → R8 |
|---|---|---|---|---|
| Keyword single | 1233 (1167–1388) | 1220 (1119–1342) | −1.0% | 209 → 220 |
| BM25 single | 1126 (1035–1185) | 1153 (1039–1556) | +2.4% | 241 → 255 |
| Keyword batch of four | 4527 (4345–4779) | 5086 (4716–5309) | +12.3% | 347 → 356 |
| BM25 batch of four | 4913 (4594–5118) | 5265 (4694–12617) | +7.2% | 346 → 384 |
| Compare | 19.87 (16.62–24.00) | 19.44 (17.12–27.70) | −2.2% | 240 → 247 |
| CV follow-up | 20.17 (15.13–25.13) | 19.38 (18.48–24.44) | −3.9% | 240 → 247 |

The slower four-reader batches and higher working sets warrant monitoring. Each batch still ran four catalogue, retrieval and ranking calls and 32 SQL statements. The two slow R8 BM25 batches took 12.62 and 12.44 seconds with 12.61 and 12.44 process CPU seconds. The longest overlapping ranking calls spanned 12.48 and 12.05 seconds. The second R8 block had a median of 4.75 seconds. The ranking, planner, Aurora data and assistant modules were byte-identical to R7C. Studio registration adds routes and schemas, while document renderer imports remain lazy. The measurements show no extra ranking pass or SQL work. They do not isolate the cause of CPU or memory differences. Repeat on a load-controlled host before inferring a speedup or assigning the slowdown to a specific change.

The 10,000-row R6B/R7C comparison used an alternating R6B → R7C → R7C → R6B sequence of the same harness with read-only Git copies of differing backend modules. Each revision contributed six warm queries and six batches per method. The rest of the environment was shared. Some runs overlapped other local checks, so this is an order check with imperfect load control.

| Median seconds | R6B | R7C |
|---|---|---|
| Keyword single | 5.450 | 5.760 |
| Keyword batch of four | 20.942 | 21.887 |
| BM25 single | 5.215 | 4.070 |
| BM25 batch of four | 23.265 | 21.509 |

Keyword single rose by 5.7% and BM25 batch fell by 7.5%. The previous +28.6% and +3.6% observations did not repeat at those magnitudes. No retrieval defaults or relevance judgments were changed.
