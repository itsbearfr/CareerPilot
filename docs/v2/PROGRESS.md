# CareerPilot V2 progress

- Selected run: **Phase 0 only, LOCAL**, completed 2026-12-17 (Asia/Calcutta).
- Branch: `careerpilot-v2`; initially clean at
  `d1ea084b6347c0fa12b77b518a29bb863c726258`.
- Status: **Phase 0 complete. Phase 1 prepared, not started.**
- Changed behavior, existing assertions, APIs, policies, dependencies, migrations and
  runtime feature flags: **none**.

## Delivered baseline

The [architecture inventory](CURRENT_ARCHITECTURE.md) maps all 383 baseline tracked files,
including 285 Python modules, four launch modes, lifecycle/data-flow diagrams and actual
call paths. The [feature matrix](FEATURE_MATRIX.md) covers 68 capabilities with source,
entrypoint, dependencies, status, tests, limitations, compatibility and owning V2 phase.
[API contracts](API_CONTRACTS.md) inventory 68 route definitions, request models, errors,
CLI flags and n8n inputs. [Database architecture](DATABASE_ARCHITECTURE.md) records tables,
relationships, ownership and four independent migration chains.

Added eight characterization cases, a fixed-clock synthetic listing/contact/inbox fixture,
a disposable-database-guarded regression runner and an opt-in performance harness. Existing
application/uncertainty, UI, conversation, contact-window, weekday/all-days and typed-chat
regressions remain intact. Ten V2 documents and four test/tool/fixture files were added;
only the publication allowlist and current release manifest were modified. Private logs,
screenshots, cache, environment and operational artifacts are excluded from the checkpoint.

## Actual validation

- Fresh Python 3.11.8 environment: 77 frozen packages installed; offline sync, dependency
  compatibility and both frozen Docker lock exports passed without dependency changes.
- Final collection: **1,733 cases**. Complete run: **1,733 passed, 0 failed, 0 skipped,
  0 deselected, 0 errors**, 549.39 seconds across 75 test files.
- Initial original-suite run: 1,724 passed, one existing clean-checkout directory
  prerequisite failure, 500.59 seconds. The runner supplies the ignored output parent;
  no application fix or existing test change was made. This failure remains documented.
- Final focused characterization/release check: **23 passed**, 0 failed/skipped/deselected,
  0.93 seconds. It overlaps the full suite and is not added to its count.
- Python syntax (288 files), Ruff, nine JS/CJS syntax checks, two PowerShell parsers and
  the Node rendering check passed. Four migration heads and existing migration/recovery,
  concurrency, API, mock-provider and local Chromium cases passed in the complete suite.
- Release audit: 396 reviewed files, no credential-pattern findings or missing linked
  public Markdown. Historical public-baseline manifest and runtime source bytes preserved.
- Full reproduction, per-file counts, initial failure and unavailable checks are in
  [REGRESSION_BASELINE.md](REGRESSION_BASELINE.md).

The corrected [synthetic performance run](PERFORMANCE_BASELINE.md) used 500 listings:
product API p50/p95 131.957/263.748 ms; desktop full load/search 314.181/344.067 ms;
mobile 293.472/315.457 ms; DOCX extraction 647.608/714.519 ms. A repeat discovery update
used 1,502 SQL statements. Browser runs had zero external requests, JS errors or horizontal
overflow; screenshots were visually inspected. These are local synthetic results, not
provider latency, ranking quality or production capacity.

## Risks, compatibility and next step

[Technical debt](TECHNICAL_DEBT.md) prioritizes preserving execution authority, extracting
UI-owned read projections, retaining identity aliases and separating match/readiness
semantics. Shared planning JSON/locks, row-by-row ingestion, test-marker gaps, missing
assistant extras in the Docker intelligence lock and limited UI coverage remain.
MiniLM assets, connected providers, fresh hosted images and production deployment were
not available/activated for this local baseline. The existing TestClient deprecation warning
remains. No private configuration or live external success is inferred from passing mocks.

[Compatibility requirements](COMPATIBILITY.md) preserve routes, serialized forms, IDs,
conversation context, typed-chat consent, shared verification windows, both operating-day
policies, exact approvals, budgets, STOP, leases, outbox and uncertain holds.
The [Phase 1 plan](PHASE_1_PLAN.md) begins with opportunity listing/search, pure projections
and legacy adapters, adds parity tests before extraction, and leaves execution ownership
unchanged. The baseline is ready for that separately selected local phase; it does not
authorize deployment or any real send, submission, paid inference or schedule activation.

The verified Phase 0 memory-backed PostgreSQL container was stopped and removed after
validation. Existing deployed services were left untouched. The original workspace's
working files were not changed; the existing worktree/junction was reused.

Rollback: revert this documentation/test/tool checkpoint. There are no persistent
migrations, runtime flags or application data changes to reverse. Ignored local evidence
can remain private. Do not restore operational databases from synthetic fixtures.

Local checkpoint reference: the commit containing this progress record on `careerpilot-v2`,
with subject `phase 0: establish CareerPilot V2 architecture, compatibility and regression baseline`.
Resolve its SHA with `git log -1 --format=%H -- docs/v2/PROGRESS.md`; its parent is the
baseline SHA above. No push or merge is part of this run. **Stop here; await explicit
Phase 1 selection.**
