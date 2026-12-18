# Phase 2 preparation — not implemented

Phase 2 requires a separate explicit selection. Preserve the Phase 1 opportunity service,
legacy adapters and protected execution owners. No onboarding, relational backfill,
profile-edit authority or migration is activated by this plan.

## Implementation order

1. Reproduce the verified Phase 1 checkpoint on disposable PostgreSQL. Capture the current
   planning JSON, verified profile projection, preferences, document hashes, chat snapshots,
   saved/dismissed keys, campaign grants and held operations using fictional data.
2. Define the smallest versioned profile/preference records needed for onboarding. Reuse
   `repositories.planning` for existing state and `opportunities` for read queries. Keep
   editable preferences, proposed facts, verified facts and execution grants distinct.
   Generalize tracks additively; retain `summer_2027`, `six_month_remote` and legacy aliases.
   Include versioned projects and preference fields for pay amount/currency/period, unknown
   pay handling, start dates, duration, exclusions and preferred companies. Preserve the
   legacy categorical filters while storing these new inputs; later ranking consumes them
   only through separately selected, characterized semantics.
3. Introduce nullable/defaulted relational storage only where ownership and querying need
   it. Use new migrations after public 0005; preserve all historic migration files and the
   four independent chains. Do not migrate ledgers or create a second application history.
4. Implement a dry-run-first, resumable, idempotent backfill with one authoritative writer.
   Record source/version hashes and checkpoints; preserve unknown JSON fields and all
   document, application, provider, package and saved-role references. Never silently mark
   extracted statements verified. A retry must not duplicate versions or lose edits.
5. Add a default-off profile-storage/onboarding flag and a dual-format reader. Legacy
   writers retain ownership until an explicit tested transition. Define conflict behavior
   for concurrent legacy and V2 edits before enabling a new writer. Rollback must preserve
   V2-created records, history and pending proposals without destructive downgrades.
6. Build a minimal opt-in onboarding flow in the existing authenticated workspace: choose
   synthetic demo/blank profile, bounded local PDF/DOCX import, review proposed facts,
   education/year, projects, availability, work permissions and preferences. Reuse document
   extraction and private storage; do not upload private material to public model providers.
7. Inject approved profile/preference versions into opportunity projection and its cache
   inputs. Preference edits affect recommendations; factual edits require review and never
   replace the approved snapshots/assets referenced by an existing grant or attachment.
   Preserve categorical pay and old filters; new compensation semantics belong to Phase 5.
8. Validate full upgrade/rollback journeys and legacy defaults before a local checkpoint.
   Stop after the selected Phase 2 scope; do not activate accounts, schedules or providers.

## Required acceptance evidence

- Empty checkout works with a fictional student and no private configuration/accounts.
- Original profile/document hashes and authoritative grants remain unchanged after an edit.
- Missing employer information, explicit conflicts and application readiness remain distinct.
- Backfill twice, interrupted recovery and concurrent edits preserve counts and references.
- Fresh, legacy, partially migrated and fully upgraded disposable databases behave correctly.
- Disable/re-enable the new reader without losing unknown fields, chat context, saved roles,
  typed-chat consent, contact windows, both operating-day policies, receipts or uncertain holds.
- Keep all Phase 1 snapshots, identity/filter parity, API/auth, campaign/outreach, migration,
  browser and release tests. Extend the complete suite; report skipped/unavailable checks.
- Compare the same synthetic performance fixtures, especially planning-lock duration and
  profile-version invalidation. Do not combine model quality with storage migration claims.

Risks: accidental promotion of proposed facts, competing writers, identity/hash churn,
availability-provenance changes, shared-version conflicts and leaking private profile data.
The existing discovery projector's availability-provenance mutation/cache compatibility
needs characterization before any pure-profile rewrite. Resolve Docker assistant-extra
packaging in a separate bounded change if image-based validation becomes necessary.
