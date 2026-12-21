# R4B · FreeHire India pilot readiness

22 December 2026 · local preparation on `careerpilot-v2` from R4A `7182c78370ac355a465a805e778d09a391311c13`

**Decision pending.** The existing source review rules allow the supplied FreeHire references as candidate evidence for one private personal search, conditional on separate operator approval of this exact operation and a fresh policy check. No live request was authorized or attempted during preparation. Live policy, availability, content and result quality remain unknown. Enterpret remains pending and is never a fallback. R5 has not started.

## Review record

The candidate reference is `freehire-personal-india-2026-12-22` in `backend/app/workbench/freehire_pilot.py`. Evidence supplied by the operator was reviewed on 22 December 2026. This preparation made no independent network check of the references.

- **FreeHire Terms of Service, Data licence for API plans**, dated 28 October 2026. Stated personal noncommercial use includes a tool a person runs for their own job search. Displaying postings in a product offered to others requires a plan even if the product is free. Employer and upstream rights remain applicable.
- **FreeHire API reference, Authentication and API plans.** The supplied scope covers unauthenticated personal reads including agent job search, separately from paid data access. Attribution, original source labels and upstream restrictions stay in force.

The [security guide](../SECURITY.md), [workbench host procedure](LOCAL_WORKBENCH.md) and `config/campaign_source_registry.json` require checking source permission and preserving the private personal-use restriction. The local procedure names no additional reviewer or mandatory sign-off for this scope. The tracker-specific written-permission requirement remains separate. These references confer no employer authorization, application authority or standing host permission.

The registry lists `product-freehire-india`, adapter `freehire`, board `india`, region `global` and provenance `https://freehire.me/openapi.yaml`. Its existing live flags and null permission reference are unchanged. Only the dedicated host can combine an explicitly permitted ID, resolved reference, source configuration, exact generated URL and separately confirmed proposal for one temporary member. There is no UI permission switch. Unknown, revoked, expired or mismatched evidence fails closed. A change to either registry's relevant policy or the reviewed target requires re-evaluation.

## One-run proposal

One person, one new private disposable loopback workspace, one manual operation, transient local inspection. No shared service, commercial use, redistribution, publication, training, historical dataset or link traversal. No profile data in the query, external inference, API credential, paid plan, application, message, scheduler, detail page or tracking request.

1. GET `https://freehire.me/robots.txt` with a fresh policy state.
2. Only on adequate policy evidence, budget, membership and journal health, GET the exact registered query below. The source ordinarily allows two pages of 50. The temporary copy permits only the first page, 25 rows, offset zero, text descriptions, India, no work-mode filter.

```text
https://freehire.me/api/v1/agent/jobs/search?q=title%3A%22AI+intern%22+OR+title%3A%22software+intern%22+OR+title%3A%22machine+learning+intern%22+OR+title%3A%22backend+intern%22+OR+title%3A%22full+stack+intern%22&limit=25&offset=0&description_format=text&countries=in
```

The five alternatives are `title:"AI intern" OR title:"software intern" OR title:"machine learning intern" OR title:"backend intern" OR title:"full stack intern"`. The adapter must generate the URL byte for byte. Two HTTP attempts total including failed calls. Each has a 2,097,152-byte body ceiling and a 10-second timeout. The source deadline is 60 seconds including waiting. The source interval is three seconds. The policy reader enforces at least ten seconds after the policy response and longer applicable delays or rate limits. Insufficient remaining time blocks the job request. The 60-second minimum cooldown remains in place. Expiry of a cooldown cannot reopen this operation.

Existing pinned HTTPS performs a single GET without credentials, redirects or retries. A second gate checks the exact allowed order immediately before transport. The public journal records intent before each attempt. An access denial, inconclusive or unreadable policy, wrong host, unexpected content, oversized body, rate limit, timeout, changed control or exhausted budget stops retrieval. No confirmation request, HEAD, alternate host or follow-up page is allowed.

### Local verification and trigger

Use the prepared Windows checkout, built Aurora assets, installed Chrome, Python 3.11 environment and disposable PostgreSQL binaries. No installation is part of this procedure.

```powershell
Set-Location -LiteralPath D:\CareerPilot-V2
& .\.venv\Scripts\python.exe .\scripts\freehire_pilot.py --describe
& .\.venv\Scripts\python.exe .\scripts\freehire_pilot.py --rehearse
```

The first command reports the fingerprint and receipt state offline. The second uses a recorded transport and two synthetic owners. The original `scripts\workbench_demo.py --recorded-boards` remains a distinct offline demonstration.

**Only after a separate confirmation in the same session** for this exact proposal, use the following personal invocation

```powershell
& .\.venv\Scripts\python.exe .\scripts\freehire_pilot.py --personal-once 8f6fb956e804f36918e5a6777d3dd75e48dc68edab410b43a4483d77da73bebf
```

The fingerprint identifies the reviewed parameters. It is public and carries no authority by itself. The operator controls the launch. A unique workspace and member produce a bound operation ID. The launcher creates an exclusive private receipt before servicing the session. This spends the invocation even if the window closes before the search. Do not repeat the command, delete the receipt, or use earlier approval if any material parameter changes.

The dedicated browser opens the authenticated local Aurora **Discover → Sources** panel on loopback port 8022. Select **Refresh now** once to trigger retrieval. Page load and status reads do not fetch listings. Close the window when finished. The inspection window ends after at most ten minutes. Normal teardown closes the browser and server, stops the temporary cluster on loopback port 45465 and removes its temporary directory under `private`, including jobs, journals and local notices. Only `private/freehire-india-20261222.used` with the opaque operation ID remains for replay prevention. Uncertain outcomes may add a review flag and attempt count. No listing content is stored in that receipt.

If cleanup is interrupted, leave the receipt intact. Hold the operation for review, identify this run's private directory, verify the matching loopback cluster and data directory before stopping that cluster, then remove only that disposable directory after review. Never repeat a request to clarify an uncertain outcome. No persistent database migration or change of permissions is necessary.

## Reliability fixes

**Coverage.** The failing R4A Greenhouse example used `{"jobs":[…]}` without `meta.total`. Board refresh incorrectly promoted a parsed response to complete. Greenhouse now distinguishes confirmed counts from missing, malformed and ambiguous metadata. Conflicting exact counts fail. Incomplete normalization stays incomplete. Other adapters retain their independent evidence. A successful FreeHire page always has bounded search coverage. Even a valid empty page, an equal total or a full page cannot establish catalogue completeness. Absence never proves closure.

The [API contract](API_CONTRACTS.md) separates attempts and listing calls, received rows, valid normalized records, skipped rows, distinct qualifying internships, provider total evidence and response coverage. Discover can apply additional filters. A failed or partial check preserves prior records and warns about freshness. FreeHire leads carry original attribution where provided, flag missing employer URLs, omit clickable source links and require employer verification. The assistant describes sample scope and failed or partial checks. Local watches deduplicate new vacancy notices.

**Windows journal.** The old nesting reproduced Windows error 3 at 281 characters under a disposable 188-character private root. The new workspace-relative `br/<uuid>.json` measured 233 characters at the same root, supported initial creation and atomic replacement with zero transport calls, and was removed after the test. The original board-specific denial path stays intact, as do the database operation, lease and cooldown records. Unsafe, unavailable or overly deep paths fail before transport with `journal_unavailable`. Use a short writable private root. A write failure after possible transmission preserves the last intent, marks `journal_review_required` and prevents retry. The two original regressions were red before runtime edits.

## Offline evidence

The launcher uses the authenticated workspace resolver, isolated database ownership, actual parser, R3 ingestion, Aurora and local assistant. Only the provider boundary returns synthetic data. All simulated attempt counts below include the mandatory policy request.

| Case | Simulated attempts per operation | Observed result |
| --- | --- | --- |
| Missing, mismatched, revoked or expired evidence, disabled execution, wrong owner, revoked membership, wrong operation or initial journal failure | 0 | Blocked before transport |
| Denied, malformed, unrelated or timed-out policy, excessive delay, bad type or oversized response | 1 | No listing call |
| Empty, zero qualifying, partial, ambiguous total or full first page | 2 | Bounded, never exhaustive. Skipped rows distinguish partial parsing |
| Ignored parameter, missing required fields, invalid data, 429, timeout, redirect or excess rows | 2 | Failed with no retry or false completion |
| Concurrent launch, replay and restart | At most 2 in total | No duplicate write or notification. Interrupted lease held |
| Journal update failure after policy or listing | 1 or 2 | Last intent retained and review required |

A separate recorded test of the pinned connection code blocked DNS and sockets, verified exact methods, paths, headers and saved intents, honored a simulated 14-second rate interval and rejected additional calls after success, redirect and timeout. The final Chrome rehearsal made four simulated GETs across two isolated operations. A 25-row response with provider total 48 produced one qualifying vacancy and one watched notice. The other workspace received a recorded 429. Both results passed desktop and mobile status checks, four panel axe scans and overflow checks. Viewing, assistant use and replay added zero provider attempts. Both workspaces were removed. **Actual provider HTTP attempts during preparation were zero.**

## Regression checks and limitations

Python 3.11.8, locked project dependencies, synthetic sessions and disposable PostgreSQL 17.12 with loopback, database marker, data-directory and ownership checks. Logs, comparisons and synthetic images are private under `private/v2-r4b`. No policy page, job link or original employer link was opened.

- The first full run had one failure and 2,063 passes. Rejecting a page where every row was invalid discarded a prior valid page in the existing pagination test. The adapter now checks for a wholly invalid result across the response set. The original test passed on the focused rerun. The personal page limit remains one.
- The corrected full run passed 2,064 tests in 1,179.98 seconds with zero failures, errors or skips. The Starlette TestClient deprecation warning remains. Both collection and JUnit identity checks retained all 2,002 R4A cases. All 62 new cases are in `test_r4b_pilot.py`. The corrected run used a separate database port and output directory and overlapped the earlier run and other local checks. Timings are descriptive only.
- Frontend identity comparison retained all 11 Vitest and 15 Playwright scenarios. ESLint, Prettier, Vue type checking, production build and scoped Ruff lint and formatting for 12 Python paths passed.
- Four original R4A journeys passed on the final build in light and dark themes at 1440×980 and 390×844. Each checked keyboard and refresh status, bookmark reload, a failed refresh with prior results and three panel axe scans. The harness also checked isolation, membership loss, process restart and deduplicated notice replay. It produced 16 synthetic screenshots under `private/v2-r4b/screens`. The original launcher startup check passed.
- The two operator smoke runs, member isolation smoke, legacy Node checks and R1 probes passed. The latter cover work authorization, unpaid exclusions, draft count 0 → 1 → 0, search and chat agreement, and second-result CV selection.
- A supplemental private browser harness exercised six further synthetic operations with two simulated GETs each. Empty and out-of-scope responses showed zero matching records. A partial page retained its valid lead with a stale warning and excluded it from assistant recommendations. Ignored filters and invalid records failed. A valid listing without a total showed unknown total, original attribution, no employer URL and no external link.
- One supplemental run logged a local ASGI content-length exception at shutdown. Instrumentation then counted 54 cancelled local session checks over the six cases. The frontend now reads the small session body after the existing authorization validation. Repeating those six cases with the final build yielded zero cancelled, failed or outstanding requests and no protocol exception. This is a local observation. The run did not establish a unique cause of the initial shutdown error.
- The separate R4A synthetic ingestion checks reached 10,000 rows with a repeat. The earlier 45% reader gap did not reproduce during the prior offline preflight. No new comparative projection benchmark or performance claim is included. No changes to R3 batching, locks, caching or ranking policy.

Rehearsals and focused runs overlap with the full suite. Each count describes its own check. Automated accessibility checks do not replace manual screen-reader evaluation. The prepared Chrome binary ran in isolated headless mode with synthetic responses. The interactive personal branch and live provider were intentionally left unexecuted.

## Publication and recovery

The checkpoint covers 23 reviewed paths. Four new paths join the publication allowlist and digest manifest, for 609 allowed files. The audit-only version label is `2.0.6`. No archive, deployment or repository publication is requested. The private before and after comparisons cover all 18 untracked audit files and the original [R4A report](R4A_DISCOVERY_REPORT.md).

Leave the personal launcher unused to keep the pilot off. The ordinary recorded boards do not need it. For a later authorized rollback, revert this checkpoint as a unit, rebuild the frontend locally and retain the spent receipt and any outstanding review evidence. No schema rollback is required.
