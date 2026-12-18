# CareerPilot V2 Phase 2 local report

This work starts from 29d910745dc773e3bd3d09539f7285d329c6e089 on careerpilot-v2.
The prior public baseline, four Alembic histories and earlier reports remain in place.
The feature is off by default. All examples, browser journeys and database exercises
used synthetic data in a separate worktree.

## Checkpoints

| Milestone | Local reference | Evidence |
| --- | --- | --- |
| 2A | 6cd00eacc8538fb51569c9206cfd8deab8207a49 | Two measurements per side, 117 targeted passes and 1,826 passes on an unchanged full rerun |
| 2B | 29853365c15076b5aa6b3f7bbca2b0ed56bf3740 | 101 targeted passes across profiles, migration and existing contract suites |
| 2C | The commit containing this report, subject beginning with phase 2c | 48 targeted passes, standalone demo and final suite below |

Use `git log -1 --format=%H --grep="^phase 2c: implement guided onboarding"` for the
last local hash. No push, merge, deployed restart, live account, production migration
or schedule activation was performed.

## Performance

[Complete measurements](PHASE_2_PERFORMANCE.md) include historical comparisons,
p50, p95, variation, SQL and methodology. Phase 1 moved two more full projections
into the browser journey. Each opened and decoded the same file 500 times. The
single-projection snapshot cut this to one, retaining duplicate precedence, per-row
isolation and fresh reads. Pure catalogue formatting now runs after the planning
transaction. No authorization result is cached.

Relative to the new native Windows baseline, the paired mean of medians fell 50.2%
on desktop, 47.4% on mobile, 56.3% for product reads, 67.7% for chat search and
60.3% for concurrent batches. SQL held at 23 per browser journey, 11 per product
read and 176 per batch. Desktop and mobile remain slower than the old Phase 0 Docker
measurements. Repeat discovery was 45.7% slower in this comparison with 1502 statements.
Unrelated controls also varied. The ingestion path is unchanged. These figures apply
to the original shared workloads, not to the new profile pages or production traffic.

## Ownership and compatibility

Previously, planning preferences and assistant metadata shared the operator JSON,
with verified facts supplied by an approved external projection. The local expansion
adds workspaces, profiles, profile_versions, candidate_facts, project_skills,
availability, preference_versions, resume_versions and legacy_import. See the
[relationship diagram](PROFILE_ARCHITECTURE.md), [migration guide](MIGRATION_GUIDE.md)
and [API contracts](API_CONTRACTS.md). Profiles own proposed changes, decisions,
history and advisory search. Planning retains old values and document metadata.
The importer validates an exact source, reserves a resumable checkpoint and commits
only a verified target. Disabling the feature leaves both stores intact.

The shared ranking, saved and dismissed role keys, baseline APIs, campaigns,
submission receipts and held outcomes stay with their original owners. The
local assistant can filter opportunity requests without replacing the context or
typed-sharing controls. Observed company data provides hints. A read-only matching
check uses verified skills. Preparation builds a temporary review against the original
campaign projection only when an existing policy permits it. No new campaign,
outreach ledger or execution grant is created by these workflows.

## Acceptance evidence

| Journey | Result on disposable fixtures |
| --- | --- |
| Blank student and restart | Both dashboard layouts reached the guide. Education, Python, project links, role, location, pay, winter availability and progress survived dashboard reconstruction. |
| Extract and review | Actual local PDF and DOCX workers produced NLP and backend project proposals. A corrected skill, rejection, confirmation and independent evidence states were checked. |
| Edit preferences | Preference history advanced independently. Synthetic package and attachment hashes stayed unchanged. |
| Change résumé | Two distinct versions, duplicate replay, stale upload rejection, unchanged approved base and tampered-file refusal were checked. |
| Repeated import | Empty, missing-field, partial, interrupted, concurrent, malformed, conflicting and repeated source paths were exercised. Counts, hashes and links were compared. |
| Unknown compensation | Include, exclude and separate review preserved uncertainty. Incompatible currencies and periods followed the unknown rule. |
| No integrations | The demo supplied fictional listings. Blank setup, local search, chat filters, preparation review and completion ran without provider calls. |
| Feature disabled | Legacy product and package records remained readable. Re-enabling returned the retained profile version. |

## Verification

The final unfiltered run passed 1,859 unique cases in 1,199.31 seconds with zero
failures, errors, skips or deselections. XML case identity comparison retained all
1,824 Phase 1 cases. The 35 additions are two projection cases, 22 profile and
migration cases and 11 onboarding and integration cases. The collection includes
211 browser and 331 integration markers, of which 158 overlap. No targeted count
is added to this total. The single warning concerns the existing Starlette
TestClient HTTPX deprecation. Ruff passed across backend and scripts. Node syntax
checks passed for both new files and the existing workspace language check passed.

The locked Python 3.11.8 environment ran scripts/v2_baseline.py full against a
new Windows PostgreSQL 17.12 loopback cluster with the disposable owner and
purpose marker. The harness shut down and removed each cluster. Raw synthetic
JUnit and collection evidence is ignored under private/phase2/final. Earlier
attempts remain separate. Docker was offline and no deployed service was started.

The first full Phase 2A attempt had a local Chromium startup failure before lease
assertions. The unchanged rerun passed every case. Initial profile tests caught an
offset-dependent snapshot hash, fixed by normalizing instants to UTC. A manual
screenshot check showed a clipped mobile step label. The final narrow layout uses a
step picker. The local smoke script was updated to exercise that control.

The standalone synthetic demo launcher was exercised on loopback. Local Chromium
used 1440 and 390 pixel widths with external requests blocked. Script checks,
page-error assertions, viewport checks and local screenshot inspection supplement
the API and PostgreSQL tests. No real employer portal, CV, Gmail account, contact
verification service, remote model or campaign was exercised. The review used
the existing release audit, explicit file lists and current SHA-256 manifest.
Neither screenshots nor private evidence are part of the release.

## Limits and next phase

Read [Onboarding](ONBOARDING.md) to reproduce the demo. [Technical debt](TECHNICAL_DEBT.md)
covers bounded snapshots, parser limits, missing employer data, retention and remaining
performance work. Live cutover, deployment, multi-user security, cross-browser coverage
and provider behavior remain unverified. The [Phase 3 plan](PHASE_3_PLAN.md) describes
a separate future selection. No Phase 3 implementation was started.
