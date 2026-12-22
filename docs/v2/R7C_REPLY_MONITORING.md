# R7C · Reply monitoring and follow-up controls

Parent `4ac9d7e76537fc11cb4d9e2a6f20e827b2ad0fae` on careerpilot-v2. This checkpoint exercises real local data and decision paths using entirely synthetic evidence. It grants no sending, mailbox or scheduling authority. There is no public receiver.

## Reproduce on the verified Windows checkout

Use Windows PowerShell 5.1 with the existing Python 3.11 environment, built Aurora assets, installed PostgreSQL and browser cache. Run one command at a time from the project root. The scripts require loopback ports 8022 and 45491, and 45492 for the second owner. No installation or provider configuration is needed.

```powershell
Set-Location -LiteralPath D:\CareerPilot-V2
$env:PYTHONUTF8 = '1'
$env:npm_config_offline = 'true'
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path private/phase5/browsers).Path
& .\.venv\Scripts\python.exe scripts/outreach_smoke.py
& .\.venv\Scripts\python.exe scripts/outreach_smoke.py --boundaries
& .\.venv\Scripts\python.exe scripts/evaluate_outreach.py
& .\.venv\Scripts\python.exe scripts/outreach_smoke.py --demo --seconds 60
```

The first command runs the complete student journey twice. The second checks isolation and the previous desk contract. The third checks raw MIME, accounting, interruptions, concurrent triggers and policy windows. The last opens installed Chrome in a temporary context. Omit the seconds option to allow ten minutes. Close the tab to discard early. Keep the terminal open through teardown.

Ask the prefilled question. Continue with “Show the ones with unknown pay separately. Which roles actually mention Python?”, “Compare the first two matches and explain which one fits my projects better.” and “Prepare a CV for the second one and draft an enquiry about the start date. Don't send anything.” The result should be Example monthly. Open in Outreach, choose CV v2, revalidate and save. Inspect the evidence and SHA-256 before choosing Approve this simulation and then Simulate send. Check simulated history, then add the fictional recruiter reply. Timing still needs confirmation.

## Ownership and evidence

The dashboard's workspace grant and document root select the owner. The disposable transport must match the database, local account, private directory, engine and purpose marker. Scripts verify ownership before fixture writes. The host's original session guard stays active for requests. No deployment, new database schema or migration is required. Fresh fixtures use the existing migration heads. The disabled desk creates a legacy row, the enabled app preserves it and the disabled desk reads it back unchanged beside R7 state.

The operation owns its acceptance, delivery facts, cursor and suppression. IncomingCommunication and CommunicationNotification own the event and private notice. Planning projects a bounded summary. The content and notice, STOP decision for follow-up, cursor and projection commit in one database transaction. The fixture stores its transport observations independently. No second accounting ledger, inbox or outbound worker was added.

The visible status links the same role and review on the dashboard, opportunity details, Applications and Calendar. “Outreach status” reads the same summary in chat. The simulation is displayed separately and creates no application, appointment or interview metric. Acceptance verifies the exact package only. It does not establish delivery. A message that appears to invite an interview still requires review.

## Monitoring boundary

* Manual polling remains available with watch disabled. The optional adapter accepts an authenticated caller's configured subscription and account with a bounded synthetic Pub/Sub envelope. A high-water mark requests history. It cannot create mail, consent or a delivery fact. The caller would still have to authenticate real notifications. No callback, subscription, watch registration, credential or scope was provisioned.
* The recording double supplies explicit page boundaries per original operation. Up to four pages of ten items are processed per invocation. Nonconsecutive history IDs are allowed. A missing boundary, an expired cursor or incomplete pages keep coverage partial. No read capability means unavailable. A complete empty result means confirmed zero only within the known thread and exact reference scope. A check older than 300 seconds is stale. The UI distinguishes loading and offers another bounded check. A failed renewal shows the polling fallback.
* New effects require the workspace, account, accepted original operation and provider ID, sender, recipient and exact RFC reference. Detached notices also require the synthetic delivery sender and a delay or bounce classification. Subject or company similarity cannot establish a link. A second incoming message ID from a different account is rejected. This conservative fixture adapter may hold legitimate real-world replies with incomplete headers.
* The existing bounded monitor normalizes MIME, ignores attachments and extracts safe text. The UI uses escaped fields and review proposals. Hidden instructions, forwarded text and links are never executed. No images or arbitrary message links are fetched. The original text remains in the private disposable communication record. The projection holds at most 50 event summaries. No message body is sent to a model.
* Polling after a committed reply never clears its hold. The test interrupted acknowledgement after cursor 5 with a partial page, repeated that message through cursor 7 and raced three consumers including an older notification. One event, one notice, one sticky opt-out. Missing pages, unreadable history, failed renewal and an expired cursor were also exercised. Recovery never widens the scan.

## Event matrix

| Evidence | Local decision |
| --- | --- |
| Interest, information request | Stop follow-up. Propose a question for review. |
| Interview, assessment | Stop and suggest reviewing the evidence. Preserve original date and zone. “Friday at 3” remains unresolved. |
| Rejection, offer, application confirmation | Stop. No automatic case or submission transition. |
| Vacation or auto-response | Hold without asserting a human response. |
| Opt-out mixed with interest | Suppression wins. No reply suggestion. |
| Permanent failure or delay | Record bounce or delay independently and hold. |
| Unbound, conflicting, unrelated or unsafe text | Reject invalid association or hold for manual review. |

## Recorded outcomes

| Cumulative stage per connected journey | Attempts | Capacity | Follow-ups | Inbound / notices |
| --- | ---: | ---: | ---: | ---: |
| R6 preview, saved review and explicit approval | 0 | 0 | 0 | 0 / 0 |
| Recorded acceptance | 1 | 1 | 0 | 0 / 0 |
| Recruiter request for information | 1 | 1 | 0 | 1 / 1 |
| Replay, restart and advance past both due windows | 1 | 1 | 0 | 1 / 1 |

Both screen sizes used separate clusters. No application, external outbox message, inferred delivery or external request. A separate preparation barrier injected a reply after child reservation and before dispatch. Zero child attempts, a held reservation and one event and notice after restart. The negative controls reject a wrong address, changed PDF, duplicate charge, false delivery and an incorrectly cleared hold.

## Follow-up policy

No actual schedule is active. The ordinary demo has no follow-up grant. Students may propose a new calendar with a draft revision. It cannot rewrite an existing manifest. Positive fixtures explicitly pin each supported calendar and the acceptance amendment, independently of a new search. The older delivery-required path still needs separate delivery evidence. Actual admission uses campaign permission, parent validation and ledger dispatch, including current thread, expiry, shared daily accounting, no outstanding child and the minimum one-day spacing. Each fresh synthetic prospective window is distinct, limited to seven days. The original campaign and message approvals remain unchanged.

Original Tuesday 22 December 2026 at 13:30 IST. All-days produced 26 and 31 December at 13:30. Weekdays produced 28 and 31 December at 13:30. Both reached the same thread exactly twice, one charge on each date. The MIME References and In-Reply-To matched the original. A third sequence failed validation. Tests also cover local midnight, before and at due times, stale checks, closing hour, expiry, overdue bursts and delivery uncertainty.

A separate invited application simulation accepted one exact package without creating an application record. The detached bounce replay produced one event and one notice. Missing and mismatched transports were rejected. A new all-days proposal cleared the saved approval and left the previous manifest unchanged.

## Regression and release

The original 2,145 pytest identities are compared by collection and by JUnit identity. An extra six R7A, nine R7B and 33 R7C cases bring the passing total to 2,193 with no missing identities, skips, failures or errors. Targeted tests overlap that suite. Separate frontend identity checks retain the original eleven Vitest tests and add two component tests. All fifteen original Playwright scenarios are separate from the connected script runs.

The R1 probes, R2 browser isolation and recovery, R3 ingestion and readers, four recorded R4 journeys, two R5 journeys and two R6 journeys use local fixtures. The R5 evaluation results matched all four previous tracks after removing timing fields. The default ranking engine is unchanged. R6.1 passed all 50 cases with two local graph cases, no skips, no real inference and zero dispatches. The original reorder negative control remained byte-identical. The R3 logs retained 9 ingestion and 57 reader records with the previous call counts.

Ruff, formatting for all affected Python files, ESLint, Prettier, typecheck, the production build and scoped axe checks passed. Eight repository-wide formatting findings are byte-identical to R6B. The existing Starlette TestClient deprecation warning remains. Screenshots and diagnostic artifacts are ignored under `private/v2-r7`. The audit-only release gate checks staged file digests and publication paths. All eighteen untracked audit documents and the protected earlier artifacts remain outside this change.

## Measurements

Windows PowerShell 5.1 ran the evaluator through the authenticated host. Six samples each on a four-opportunity fixture with four saved reviews gave the following results. Query counts include workspace verification. Reopen includes fetching the queue version, and the monitoring measurement includes the durable update. Each measurement guarded the full ranking function.

| Action | Median ms | Maximum ms | SQL statements | Full rankings |
| --- | ---: | ---: | ---: | ---: |
| Review list | 42.71 | 46.27 | 10 | 0 |
| Reopen known draft | 86.41 | 130.85 | 28 | 0 |
| Refresh one timeline | 19.82 | 43.40 | 9–10 | 0 |

These are local fixture measurements. A changed catalogue order may require a linear identity lookup. Reopening a known review does not rank the catalogue. Larger deployments, real network latency, browser extensions and provider consistency remain unmeasured.

The first benchmark overlapped the Python suite and browser checks. At 10,000 listings the R6B historical comparison and CV medians were 20.8 and 20.2 ms. This loaded run measured 29.2 and 26.0 ms. Warm keyword and BM25 medians rose from 1,183 and 1,138 ms to 1,922 and 2,247 ms respectively. Four-reader elapsed time rose from 5.62 to 9.67 seconds for keyword and 4.73 to 11.16 seconds for BM25. Different machine load limits causal comparisons. Ranking, planner, dialogue and the R6 assistant bridge remain byte-identical.

A repeat without the other suites kept SQL counts unchanged. Direct comparison and CV preview at 10,000 each used 11 SQL statements and zero catalogue calls, rankings, case reads or global projections. Their medians were 18.5 and 16.9 ms. At 500 the medians were 16.9 and 18.3 ms. These results do not show a repeatable direct-lookup slowdown.

| Other measurements | Historical median | Repeat | Change |
| --- | ---: | ---: | ---: |
| 500 keyword warm | 101.8 ms | 118.8 ms | +16.7% |
| 10,000 keyword warm | 1,182.8 ms | 1,520.8 ms | +28.6% |
| 10,000 keyword four-reader elapsed | 5,619 ms | 5,312 ms | −5.5% |
| 10,000 Discover | 1,869 ms | 1,671 ms | −10.6% |
| 10,000 chat search | 1,468 ms | 1,114 ms | −24.1% |
| 10,000 BM25 warm | 1,138 ms | 1,034 ms | −9.2% |
| 10,000 BM25 four-reader elapsed | 4,730 ms | 4,902 ms | +3.6% |

The slower keyword warm timings merit a controlled follow-up. No ranking change was made. This is one repeat against historical runs, with three warm observations and three four-reader batches per method. Other slower repeat values include the 500 keyword read-only observation (+16.8%), the 10,000 BM25 read-only observation (+4.9%) and individual cold observations for keyword (+7.3% and +7.6%) and 10,000 BM25 (+5.1%).

## Rollback and remaining boundaries

Close the disposable demo to discard its local records. For a local rollback set `CAREERPILOT_AURORA_OUTREACH=0` before launch, or restore the R7B build for the earlier controlled handoff. The new fields are optional data on existing records. No destructive rollback, grant extension or automatic release of uncertainty is appropriate.

The live connector remains unverified and disabled. A future live deployment would need separate operator authority, verified identity and grants, an authorized mailbox, provider-side receipt and sender validation, account-specific monitoring coverage and privacy review. Push would additionally require trusted subscriber authentication, watch provisioning and renewal, cursor recovery and restricted infrastructure. The synthetic history adapter is intentionally narrower than a general inbox reader. The script exercises the existing typed executor with a selected fixture and direct worker redelivery. Production n8n, OAuth, public callbacks, live mail and schedules were never used. No changes were made to live discovery, the spent FreeHire receipt, Enterpret or deployed services.
