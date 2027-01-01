# Local integrations and launch checks

This record covers application revision `6c37804`. The Windows installation is for one person using the existing Windows account. Keep it on loopback. No live service, scheduled execution or public deployment was enabled.

## Using the new features

- For semantic matching, go to **Discover → Personalised search & match evidence**. Enter preferred terms, select **minilm** under **retrieval** and choose **Check matches**. **hybrid** mixes keywords with semantic similarity. **rrf** combines BM25 and MiniLM rankings. A match score cannot override eligibility or approve an application. There must be eligible listings to rank.
- The existing shortcut works offline. It checks a local installation marker and pinned files. The matching model does not generate chat responses. The optional cross-encoder is separate.
- To preview a public GitHub project, first close the desktop session. Select only a repository you have permission to read. Run the following in PowerShell only when intentionally authorizing a new, one-time public read. Substitute the exact repository and full lowercase 40-character commit. Each invocation performs up to two anonymous GitHub API GETs. It reads metadata and README.md only. There is no account or private repository access.

~~~powershell
$app = 'D:\CareerPilot-Personal\app'
& "$app\.venv\Scripts\python.exe" -E -s -B "$app\scripts\preview_public_project.py" --repository 'OWNER/REPOSITORY' --revision 'FULL_COMMIT_ID' --read-public-readme-once
~~~

In **Résumé Studio**, open **Selected GitHub project** and choose **Preview selected project** within five minutes. The snapshot is single-use. The previewed text is untrusted. Proposing the link does not establish that you wrote the project. Review the contribution yourself. A missing file, nonpublic project, changed selection or unsupported response stops the operation. Reopening the normal shortcut makes no GitHub request.

## Evidence and limits

### CP066 and CP151 · Local matching

The pinned Apache-2.0 MiniLM revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` supplied five assets totalling 23,524,340 bytes. The runtime checks byte counts and hashes for all five, including the tokenizer. The graph and tokenizer are loaded from verified bytes. No download occurs at startup. The files remain in protected local storage outside Git.

On the six frozen held-out queries in `evaluation/r5_cases.json`, the following table compares each final order against keyword search. Wins, ties and losses use NDCG at 3. Precision at 2 counts the fraction of the twelve top-two slots with relevance of at least two.

| Method | NDCG at 3 | Relevant in top two | Wins | Ties | Losses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Keyword | 0.54438 | 6/12 | — | — | — |
| BM25 | 0.66506 | 6/12 | 3 | 3 | 0 |
| MiniLM | 0.67494 | 10/12 | 6 | 0 | 0 |
| Hybrid | 0.60511 | 7/12 | 3 | 3 | 0 |
| RRF | 0.65026 | 7/12 | 5 | 1 | 0 |

MiniLM won on backend, vision, platform, mobile, language and language-data. BM25 and hybrid tied on backend, vision and mobile. RRF tied on mobile. All methods passed the three policy settings across 15 connected cases with no fallback, eligibility violations or false exclusions. A disposable browser journey checked real model selection, the model revision, cold and warm reads, reuse of cached vectors, hybrid and RRF. The installed copy also completed offline inference.

The first extended rehearsal made a new search before comparing the original workspace across restarts. This changed recent history. Both unchanged restart assertions now run before new searches. The final rehearsal passed across three application instances. The sample is small and synthetic. Keyword remains the default. The separate cross-encoder comparison still needs reviewed weights. No independent user outcomes are claimed.

### CP108 · Project evidence

A separately authorized test used the public repository at revision `a7e6399`. Both anonymous GitHub requests returned 200. The adapter's 23 excerpts matched the pinned README. The read authorization is spent. No repeat request, repository write or automatic approval occurred. The desktop handoff, proposal, replay and expiry checks used recorded data with no second live read.

### CP098 and CP102 · Gmail controls

An explicitly empty scope list used to fall back to the requested scopes. This allowed an invalid grant through a local check. Five negative tests reproduced the problem, then passed after the fix. Two more tests covered draft permission loss. The transport rechecks scope before writes and reads. A failed preflight clears the previous binding. Inbox monitoring, acceptance, reply and delivery checks used synthetic data only.

### CP119 · Worker delivery

A real, separate Celery worker consumed a disposable SQLite queue with eager execution disabled. A stale revision was denied. Duplicate delivery of the correct revision produced one durable attempt and five distinct unsent outputs. The test closed its temporary cluster and removed the queue. An earlier Windows file lock during cleanup was fixed by releasing pooled SQLite connections. The test did not run Redis, Docker, n8n or a recurring schedule.

### Test scope

The final targeted run passed 738 tests in 48 modules on disposable PostgreSQL with zero skips, errors, failures or outside attempts. The quick suite on `6c37804` passed 45 smoke tests and four ranking checks. Ruff lint passed. The quick suite still reports eight pre-existing formatting findings and a Starlette test client deprecation warning. Counts overlap. See [earlier full-suite coverage and latency](LOCAL_ACCEPTANCE.md).

Reproduce from a prepared development tree with the personal app closed. Model checks require the pinned files on disk. The Celery check requires the existing isolated worker dependencies. The ordinary offline verification works without the optional assets.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -B scripts\verify_personal.py --models
& $python -B scripts\evaluate_ranking.py --track held_out --models
& $python -B scripts\evaluate_ranking.py --track end-to-end --models
& $python -B scripts\verify_celery_process.py
~~~

## What still needs a decision or external proof

| Area | Working now | Next prerequisite |
| --- | --- | --- |
| Discovery | Manual and CSV imports, recorded board checks | Current permission for a named board, limits and a fresh source-policy review. The old pilot grant is spent. |
| Generative assistant | Local tools, evidence checks and previews | Separately approved local runtime and generation weights. No new downloads requested at startup. |
| Gmail | Reviewed draft flow, scope and account checks | A dedicated Google Cloud desktop OAuth client and a test mailbox, with consent entered locally. Start with account verification only. |
| Sending and replies | Recorded transport, suppression and uncertain-outcome holds | Separate grants for a known test thread, one test draft and any exact test send. A watch requires its own subscription. |
| Calendar | Local agenda, ICS export and durable mapping tests | A private test calendar with separate consent, a scoped test event and agreed cleanup. |
| Daily automation | Manual runs and isolated worker tests | An approved broker and worker environment, delivery verification and a separate schedule decision. |
| Cloud backup | Private local backup and restore, simulated versioned storage | Approved private versioned test bucket and scoped access. Test a synthetic file only. Never upload the local backup ZIP with credentials. |
| Production | Local quality and release checks | Hosted identity, deployment and recovery testing, independent screen-reader testing, consented evaluation labels and a performance target. |

Keep real account secrets in the operating system vault. Do not paste tokens or passwords into chat. A connection grants no permission to send messages, contact employers or submit applications.
