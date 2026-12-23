# R11C · Analytics and private digests

## Scope and ownership

The member's authenticated workspace selects the database and R9 namespace.
Overview, the R6 reporting answer, Calendar analytics and R10 private reviews
use workbench/reporting.py. Neither the URL nor a model selects a member,
a simulation or a provider. Reports use the private planning snapshot and
existing ledgers. They do not change communication, applications, approvals
or budgets. Standalone report reads use repeatable read and revalidate the
member. Browser responses require the current scope and a final session
check. There is no shared report cache.

Choose Analytics and private status on Calendar or follow the Overview link.
The date filter uses local calendar days in the selected IANA zone, from
the first day inclusive to the end date exclusive, up to 366 days. The default
is this month through today in the profile zone, falling back to UTC. The
cutoff is the server observation instant. Dates alone cannot establish an
instant for a response interval. Each read is a new snapshot. Late data
can change subsequent reads, while a finished digest remains historical.
The legacy Insights window and denominator have not changed.

## Metric dictionary

Every count below is a distinct count over authorized dated records in the
window through the cutoff. Its numerator is the qualifying set. Absolute
counts have no denominator. The status panel identifies missing timestamps
and unavailable catalogue decisions. These are known records, not a census
of activity outside CareerPilot.

| Measure | Unit, owner, time and exclusions |
| --- | --- |
| Discoveries | One canonical legacy key in the visible catalogue, by observed_at. Repeated observations collapse. These records describe current retained coverage. First-ever discovery history can be incomplete. |
| Evaluated and eligible | Distinct listing keys with an explicit eligible or ineligible decision, and the eligible subset. Use evaluated_at or the dated listing observation as a snapshot proxy. No on-demand reranking or inference from keyword hits. |
| Saved | A retained save event per catalogue key by event time. Excludes clicks and missing listings. This is save activity, distinct from current bookmark inventory. |
| Review drafts | One unsent R7 review per draft key at its saved timestamp, excluding sent, accepted or cancelled items. Verified rehearsal views can also count R10 review items by run item key. These have no acceptance credit. |
| Supported applications | One assisted real-opportunity preparation ID with a submitted_at and a corresponding assisted_report history transition to submitted. Uses the reported submission instant. Neither a package, approval, enquiry nor a portal visit suffices. The recording test inserts a labelled historical snapshot only in a disposable workspace. |
| Original enquiries | One accepted R7 operation bound to the member's enquiry, exact package hash, verified receipt and recorded acceptance or manual reconciliation. Use the verified audit instant. |
| Follow-ups | One accepted child operation by its own verified audit instant. Require original operation, same account and receipt thread and verified acceptance. No new original or reset of the clock. |
| Provider acceptances | Distinct accepted original and follow-up operations combined. Receipt evidence alone says nothing about delivery. Rehearsal transport results are simulations. |
| Bounces | One known bounce per linked original by verified incoming delivery classification and received time. An address failure remains in the original denominator. |
| Human messages and threads | Incoming communication IDs after the original, by received_at. Require the same account, parent and thread with positive human classification. Exclude automatic, unrelated, delivery, review and opt-out categories. Count a responding thread once per selected period even if it also had an earlier response. |
| Confirmed interviews | One still-confirmed or rescheduled round by stable agenda ID. Use the first retained confirmation receipt, including a dated reschedule when it is the first confirmation. Calendar instead shows the current appointment time. Exclude invitations, unresolved proposals, cancellations and personal reminders. |
| Offers | One later offer transition per supported application by history time, or one human offer per linked enquiry by incoming time. Never join identities on company name. |

For the original-enquiry cohort, select original threads in the period.
Look through the observation instant for the first linked human reply at
or after each original, including later periods. Rate is distinct responding
threads divided by accepted originals, including bounced originals. Median
hours is the median of those first-response intervals among responders.
The separate periodHours requires the reply in the same window. Pending
means neither a human reply nor a bounce. Cohort interviews count original
threads with a confirmed round. The application cohort counts submitted IDs
with later interview or offer evidence through cutoff, once per ID for each
outcome. An application alone supplies no mailbox reply evidence.

Monitoring is complete only if all included accepted originals have complete
coverage checked within five minutes. Unavailable, partial or stale coverage
suppresses the rate, median and pending count. An absent inbound count then
reads unknown. Observed positive counts remain lower bounds. With complete
coverage, zero responders from a positive denominator is zero percent. A zero
denominator has no rate.

Select a measure for its contributing records, dates, links and accessible
breakdown by source, role, company, historical CV version or strategy.
Missing dimensions stay unknown. Application and enquiry links use separate
namespaces. Linked outcomes on the original records may be later than the
period end. No attribution is made by proximity, and these small groups
cannot establish causation. Historical coverage depends on retained review
bindings, application history and the calendar's revision limit. Some links
open the owning list and require choosing the record there.

## Private reviews

Morning digest and Weekly analytics are R10 templates. Rehearsing a reviewed
rule uses the existing R9 member grant, claim, attempt and completion fences.
The in-app review covers one or seven local days including today, with a
separate month snapshot, actions, unresolved times, upcoming events through
the next seven days, due-today count and recent changes. It stores at most
eight event links and ten recent changes. A repeated occurrence returns
the same run. A fresh occurrence is necessary for fresh data. There is no
new timer. Private status includes the oldest monitoring check, job backlog,
held jobs and unresolved bound operations, plus the last successful job
with a recorded finish timestamp. Older records can lack this field.

## Independent January arithmetic

The five accepted originals each contribute one denominator unit. A and B
respond after 6 and 18 hours. C has only an automatic message. D bounces.
E has two policy-permitted follow-ups and no response. The result is
2 / 5 = 40%, median (6 + 18) / 2 = 12 hours, two pending originals, seven
accepted outbound messages, two distinct human messages in two threads,
one bounce, one confirmed interview and zero supported submissions.
The replayed confirmations and bounce, one unrelated message and five
unsent R10 reviews add no accepted messages. The R7 adapter, PostgreSQL
records, API, Overview, assistant and both digest month snapshots agree.
An isolated second workspace has one labelled application with three history
rows, one confirmed interview and one offer, and no original enquiry.

The local window starts at 18:30 UTC on 31 December 2026 and ends at
18:30 UTC on 31 January 2027. The evaluator checks the result again after
the window closes and checks stale monitoring later. The response clock
control uses 4 January at 10:00 IST through 8 January at 13:00 IST. The
Friday follow-up at 10:00 leaves 99 hours elapsed. The evaluator rejects three hours. Separate
cases cover a boundary reply outside the period, zero denominator, missing
monitoring, duplicate messages, late outcomes and two periods on one thread.
These are deterministic synthetic tests. They establish no real delivery,
employment, provider connection or application submission.

## Performance protocol

Same Windows checkout, interpreter, locked environment, disposable local
PostgreSQL and TestClient. One warm-up and three measured trials **per row**.
Values are median elapsed seconds (min–max), calls seen by SQLAlchemy on the
workspace engine, and maximum sampled process working set in MiB. Memory
samples are taken at 20 ms intervals including endpoints. This measures process
memory. It excludes PostgreSQL and does not measure allocation deltas. Four readers start
at a barrier on separate clients. Times and calls are for the entire group. Independent read/write trials use fresh synthetic hosts.
Tests are local and too small for percentile or production capacity claims.

### Matched control

R11 flags off, same 500 and 10,000 listing catalogues as the R10C capture
before runtime edits. Every fifth role is AI, the others backend. The seven
cleared rows have verified synthetic contact history. Each inline manual
run prepares exactly five distinct unsent items. Each replay checks the
same job count and item IDs. There is no provider transport.

| Roles | Operation | R10C seconds | SQL | MiB | R11 seconds | SQL | MiB |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | R5 search | 0.099 (0.095–0.113) | 8 | 160.8 | 0.104 (0.095–0.104) | 8 | 162.4 |
| 500 | Four R5 readers | 0.239 (0.238–0.331) | 32 | 165.2 | 0.307 (0.241–0.366) | 32 | 167.5 |
| 500 | Legacy preview | 0.108 (0.106–0.110) | 9 | 165.1 | 0.062 (0.056–0.066) | 9 | 167.4 |
| 500 | Overview | 0.043 (0.033–0.053) | 10 | 165.3 | 0.029 (0.029–0.032) | 10 | 167.4 |
| 500 | Legacy Insights | 0.013 (0.013–0.017) | 9 | 165.3 | 0.013 (0.013–0.016) | 9 | 167.4 |
| 500 | R10 preview | 0.085 (0.084–0.086) | 27 | 165.9 | 0.122 (0.092–0.123) | 27 | 167.7 |
| 500 | Five drafts | 0.209 (0.197–0.229) | 243 | 166.0 | 0.335 (0.307–0.355) | 243 | 168.1 |
| 500 | Replay | 0.008 (0.008–0.011) | 7 | 166.0 | 0.012 (0.012–0.013) | 7 | 168.1 |
| 10,000 | R5 search | 1.150 (1.095–1.955) | 8 | 224.1 | 1.367 (1.092–1.786) | 8 | 226.4 |
| 10,000 | Four R5 readers | 5.176 (5.159–5.692) | 32 | 356.2 | 4.848 (4.684–5.797) | 32 | 362.4 |
| 10,000 | Legacy preview | 1.112 (1.027–1.461) | 9 | 251.7 | 1.136 (1.004–1.172) | 9 | 245.7 |
| 10,000 | Overview | 0.629 (0.622–0.645) | 10 | 247.2 | 0.348 (0.336–0.349) | 10 | 244.9 |
| 10,000 | Legacy Insights | 0.082 (0.064–0.106) | 9 | 244.7 | 0.074 (0.062–0.079) | 9 | 240.4 |
| 10,000 | R10 preview | 1.648 (1.553–1.820) | 27 | 255.9 | 2.060 (1.664–2.124) | 27 | 250.9 |
| 10,000 | Five drafts | 2.158 (1.983–2.170) | 243 | 256.2 | 1.738 (1.620–1.754) | 243 | 251.7 |
| 10,000 | Replay | 0.011 (0.011–0.011) | 7 | 243.5 | 0.009 (0.009–0.009) | 7 | 239.7 |

The observed SQL breakdown for both catalogue sizes is unchanged.

| SQL group | Preview | New five-draft occurrence | Replay |
| --- | ---: | ---: | ---: |
| Advisory lock | 1 | 18 | 1 |
| Planning state reads | 4 | 80 | 3 |
| Database SHOW and purpose marker | 0 | 15 + 15 | 1 + 1 |
| Other SELECT and SET | 0 | 25 + 10 | 1 + 0 |
| Workspace, profile, version, facts, availability, preferences, CV versions | 7 | 42 | 0 |
| Recruiter contact and outreach reads | 7 + 7 | 12 + 12 | 0 |
| Planning inserts, updates, deletes | 0 + 1 + 0 | 2 + 11 + 1 | 0 |
| **Total** | **27** | **243** | **7** |

The initial selection and each of five effects revisit the seven candidate
tables. Contact and outreach evidence is checked for seven candidates and
again for each of the five effects. Planning reads span the book, ledger,
attempts, task and transactional fences. Locking, database identity,
membership, lease, STOP and evidence checks must remain at the point of
use. Repeated immutable reads are a possible future profiling target.
No limits, timeouts or transaction safeguards changed.

### R11 enabled

Each catalogue includes the five January R7 originals and their recorded
history, plus 50 independent recorded rounds with 50 revisions. There are
51 confirmed rounds, one per identity. Fixture setup and assertions are outside
the timed region. The drill-down is the original
enquiry page with supporting outcomes. Digest creation is one writer
running the R9 inline lane. Four-reader timing is for read endpoints only.

| Roles | Operation | Concurrent clients | Seconds | SQL | MiB |
| ---: | --- | ---: | ---: | ---: | ---: |
| 500 | Overview | 1 | 0.090 (0.084–0.092) | 20 | 168.7 |
| 500 | Overview | 4 | 0.291 (0.282–0.313) | 80 | 173.8 |
| 500 | Agenda | 1 | 0.029 (0.028–0.029) | 9 | 173.8 |
| 500 | Agenda | 4 | 0.095 (0.094–0.110) | 36 | 174.3 |
| 500 | Report | 1 | 0.041 (0.035–0.042) | 18 | 174.2 |
| 500 | Report | 4 | 0.122 (0.121–0.127) | 72 | 174.4 |
| 500 | First enquiries | 1 | 0.037 (0.036–0.038) | 18 | 174.3 |
| 500 | First enquiries | 4 | 0.147 (0.090–0.149) | 72 | 174.6 |
| 500 | Weekly digest | 1 | 0.095 (0.075–0.107) | 106–110 | 174.4 |
| 10,000 | Overview | 1 | 0.709 (0.634–0.758) | 20 | 220.2 |
| 10,000 | Overview | 4 | 2.164 (2.095–2.798) | 80 | 269.1 |
| 10,000 | Agenda | 1 | 0.021 (0.018–0.027) | 9 | 234.8 |
| 10,000 | Agenda | 4 | 0.068 (0.068–0.069) | 36 | 231.9 |
| 10,000 | Report | 1 | 0.255 (0.233–0.279) | 18 | 228.8 |
| 10,000 | Report | 4 | 1.645 (1.568–1.770) | 72 | 231.2 |
| 10,000 | First enquiries | 1 | 0.353 (0.276–0.393) | 18 | 228.1 |
| 10,000 | First enquiries | 4 | 1.011 (0.749–1.098) | 72 | 230.9 |
| 10,000 | Weekly digest | 1 | 0.816 (0.748–0.933) | 106–110 | 229.8 |

### Investigating observed differences

In the matched control, 500-row preview rose from 85 to 122 ms and five
drafts from 209 to 335 ms. At 10,000 rows preview rose from 1.648 to
2.060 s while the five-draft median fell from 2.158 to 1.738 s. The
original R5 search and four-reader measurements also varied. To investigate,
two fresh Python processes used separate disposable databases. One loaded
the changed backend modules at R10C directly from local Git objects, and
the other used R11. Neither checked out a different tree. They alternated
first position across six measured pairs after one warm-up. An initial
extension to seven occurrences ran beyond the synthetic ledger's coverage
and failed the five-item assertion. The measured comparison starts three
seconds earlier to keep all seven instants within the original coverage.
No eligibility gate, assertion or application limit was relaxed.

| Roles | Action | R10C seconds | R11 seconds | R11 slower | Calls each |
| ---: | --- | ---: | ---: | ---: | ---: |
| 500 | preview | 0.2336 (0.2209–0.2595) | 0.2242 (0.2179–0.2595) | 1 / 6 | 27 |
| 500 | manual | 0.6104 (0.5158–0.6331) | 0.6136 (0.5182–0.7034) | 4 / 6 | 243 |
| 500 | duplicate | 0.0231 (0.0170–0.0278) | 0.0201 (0.0173–0.0284) | 3 / 6 | 7 |
| 10,000 | preview | 3.5486 (3.3372–3.7558) | 3.4956 (3.4581–3.8652) | 4 / 6 | 27 |
| 10,000 | manual | 3.7824 (1.8352–3.8459) | 3.7523 (3.7200–4.0726) | 3 / 6 | 243 |
| 10,000 | duplicate | 0.0190 (0.0159–0.0284) | 0.0227 (0.0179–0.0263) | 4 / 6 | 7 |

The initial preview and five-draft slowdowns did not repeat at a similar
magnitude. The paired five-draft medians differed by less than 1% in both
sizes. The 10,000-row replay median was 3.7 ms higher with overlapping
ranges. Absolute latency varied across test sessions. These small samples
cannot rule out smaller regressions.

With R11 enabled, Overview reads the report in addition to the legacy list.
This uses 20 SQL calls in the recording workspace versus 10 in the flag-off
control. The datasets differ in event history, so this is an incremental
workload, not a controlled causal latency estimate. Standalone report and
record reads scan the visible catalogue but do not run the ranker. Only
the requested drill-down dimension is grouped. The existing pack and
calendar reads do not rerank. Preview and rehearsal still use R5.

The weekly digest takes two reporting snapshots, one monthly and one
weekly. In this simulation each snapshot also reads retained automation
runs to count unsent drafts separately. SQL went from 104 on warm-up to
106, 108 and 110 across successive histories at both sizes. Sharing the
same verified projection within a run is a future optimization. The
PlannerPage production JavaScript chunk grew from 11.55 to 35.02 kB
(4.33 to 11.15 kB gzip) with the three local features. Builds used
different machine loads. No production telemetry was added.

## Verification and overlap

Before R11, a recruiter classification, dated listing, private reminder and
unsent R10 item had distinct owners. The calendar, ICS helper, practice
preview and Insights already existed, but lacked a shared round history,
evidence-bound practice state and verified conversion cohort. Initial
characterization runs retained one existing behavior per checkpoint and
failed on the missing R11 contracts (five, three and five cases respectively).
All R11 tests pass on the completed local implementation.

- R10C collection of 2,267 Python IDs and marks, including 37 R10 cases,
  matches the final collection after removing the 24 new R11 tests. All
  original JUnit identities are present too. Full run passed 2,291 in
  1,076.19 seconds with zero failures, errors, skips and attempted
  non-loopback connections. The existing Starlette TestClient deprecation
  appeared once. The package_hash forged-receipt case took 4.959 s.
  Its four siblings took 5.496, 5.706, 6.358 and 8.585 s. No repeat of
  the prolonged interruption and no conclusion about its earlier cause.
- The 1,671 cases with neither mark, 409 integration-only, 53 browser-only
  and 158 with both marks are disjoint. The 643 with a database fixture
  overlap those groups. The 125, 131 and 158 targeted checks also overlap
  the suite. Counts below are separate runner results, not additive.
- Production build, Vue type check, ESLint and Prettier passed. All 15
  Vitest names and all 15 Playwright identities matched and passed.
  The frontend scenarios took 39.3 seconds. R11 uses additional connected
  Playwright checks with axe, keyboard navigation, no horizontal overflow,
  dark desktop at 1440 and light mobile at 390. Browser evidence and
  disposable data stay private. An early stale-report test incorrectly
  bound Playwright's request to the context argument. The corrected
  callback checks a no-store response and switches the member while
  the report is buffered. The expired shell retains no report.
- Ruff lint passed. All 21 touched Python files pass formatting. The eight
  unchanged baseline formatting findings remain in dashboard/product.py,
  intelligence/local_tailoring.py, repositories/planning.py, test_local_qwen.py,
  test_opportunity_api.py, test_v2_baseline.py, scripts/v2_baseline.py and
  scripts/v2_performance.py. Their contents match the R10C commit.
- R1 language, capture, parity and both referral smoke paths passed. R2
  workspace isolation, R3 500-row ingestion and 10,000-row concurrent reads
  and R4 recorded discovery passed. R5 matching, original, development,
  end-to-end and held-out evaluations ran with offline retrieval. No model
  comparison was run. R6 passed all 50 cases with the installed graph
  adapter, no real inference and no dispatch.
- R7 synthetic outreach, monitoring, weekday and all-day follow-ups,
  foreign PDF and revocation checks passed. R8 exports, damaged controls,
  handoff, browser history and rollback passed. R9 recovery and Celery eager
  mode passed. The Redis client was present without a running broker.
- R10 builder, occurrence, HTTP simulation, connected automation and
  rollback checks passed. Twelve inputs collapsed to eleven roles, seven
  qualifying companies, five review drafts in silver, hazel, cedar, quartz,
  pine order. Recovery from two produced exactly five. Duplicate events
  created no new work. The approved synthetic CV v2 retained SHA-256
  211ce05f607f6645a02fa9f275249c4c7caf99a0b4934b8b4855bd0728b6b3d9.
- Of 35 separate regression commands, 34 passed on the first run. The
  R9 mobile browser timed out after five seconds waiting for the expired
  shell during a buffered account switch. The captured shell showed no
  earlier records. The suite was running concurrently. The unmodified
  command with fresh databases then passed alone at both widths. There
  is no established cause. No timeout or assertion was changed.

## Windows PowerShell 5.1

Use the existing locked interpreter and installed browser cache. The
disposable runners set their own flags after clearing provider settings.
The visible demo closes after five seconds of inspection in this check.
For interactive inspection change the demo duration to at most 600.

```powershell
Set-Location -LiteralPath 'D:\CareerPilot-V2'
$env:PYTHONUTF8='1'
$env:PLAYWRIGHT_BROWSERS_PATH=(Resolve-Path 'private/phase5/browsers').Path
& .\.venv\Scripts\python.exe -B scripts\evaluate_reports.py
& .\.venv\Scripts\python.exe -B scripts\student_journey.py
& .\.venv\Scripts\python.exe -B scripts\student_journey.py --demo --seconds 5
& .\.venv\Scripts\python.exe -B scripts\student_journey.py --rollback
```

## Rollback and remaining boundaries

CAREERPILOT_REPORTS=1 requires CAREERPILOT_AGENDA=1. Omit CAREERPILOT_REPORTS or
set it to 0 to remove report reads, chat analytics and new digest output.
Omit the preparation and agenda flags to restore the earlier views.
Keep stored history. No migration or provider account is required. A
server-side, verified disposable rehearsal is additionally required for
simulation results. No URL can opt into one. Daily and weekly rehearsal
needs R10 automations and an R9 local worker. Normal sessions remain
draft-only. The independent worker cannot adopt the member grant. Operator substitution is disallowed. Redis service, independent
Docker workers, active n8n, real monitoring and live Google Calendar
and model integrations remain untested. There were zero observed
external attempts, real messages, applications, calendar writes,
schedule activations or publications. All five n8n exports remain inactive and credential-free.
FreeHire remains spent. Enterpret remains pending. Stop at R11.
