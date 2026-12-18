# Candidate profile architecture

A workspace has a server-bound owner. The authenticated local composition root binds
both identifiers to operator. Clients cannot select another owner or workspace.
This prepares a key boundary for future account isolation. It does not implement accounts.

```mermaid
erDiagram
    workspaces ||--o| profiles : owns
    workspaces ||--o| legacy_import : reserves
    profiles ||--|{ profile_versions : records
    profiles ||--|{ preference_versions : selects
    profiles ||--o{ resume_versions : references
    profile_versions ||--o{ candidate_facts : contains
    profile_versions ||--o{ availability : contains
    candidate_facts ||--o{ project_skills : project
    candidate_facts ||--o{ project_skills : skill
```

All nine tables live under candidate_local. The Alembic version table is separate.
Workspace is the profile primary key. A workspace lock serializes creation and writes.
Every accepted edit checks expected_version inside that transaction and advances
the head. Reads use a repeatable snapshot. Profile and preference histories have
independent sequence numbers. Revision keys include the workspace. Cross-revision
project links fail composite foreign keys. The database constrains verified source,
active normalized skill/project uniqueness, date order, hours, pay and résumé digests.
Timestamp columns are timezone-aware. API instants normalize to UTC before hashing,
regardless of the PostgreSQL session timezone. The display zone is an IANA identifier.

## Lifecycle

1. Create a blank profile, start a résumé import, select labelled fictional data or
   import a trusted projection. The creation transaction records the first snapshot
   and preferences. No campaign is enrolled.
2. Enter information or extract a bounded proposal. Source, time, normalized value,
   identity and evidence reference are server-owned. Education, graduation, work
   permissions, experience, certification, achievement and portfolio entries share
   the same typed fact lifecycle. Skill category and proficiency are columns.
   Project metadata carries domain, technologies, responsibilities, contributions,
   links, completion, supporting quotations, achievements and numerical claims.
   A supplied metric must occur in its supporting text. This does not verify authorship.
3. Reject a proposal or confirm it explicitly. Corrections retain the original rejected
   entry and reference it from the new user claim. A replacement names the prior
   active fact. The old fact survives until confirmation and remains in history.
   Only the host's existing verified projection can create verified evidence.
   Self-confirmation never promotes a claim to that class. Repository links are links.
4. Each change to facts, timezone or availability appends a normalized revision.
   Projects link to active skills through exact normalized technology names. The
   snapshot digest detects changes on read. Compare two revisions or restore an
   earlier snapshot as a new revision. Restoration leaves current preferences, files,
   campaign evidence, history and packages intact.
5. Each preference save appends a complete version. Onboarding state and completion
   are mutable head fields. The five completeness signals are a reviewed name,
   education, skill, confirmed availability and target roles. Optional inputs and
   integrations do not block completion. Resolve pending claims before confirming.

## Search and execution boundary

The authenticated profile search reads saved/dismissed state, applies explicit hard
constraints before shared pagination, then displays signals alongside the original
stable ordering. Required role, location, mode, preferred company, technology and
duration are selectable. Exclusions win. Numeric minimums require a currency and period.
Paid-only disallows known unpaid listings. The explicit unknown rule controls missing
or incomparable numbers, including known-paid roles with no quoted amount under a
minimum. Review is a separate results bucket. A remote listing with no explicit
eligible countries cannot satisfy geographic restrictions automatically.

A confirmed window is scheduling information. Multiple intervals may share a track.
Legacy track strings retain their meaning. Arbitrary named tracks have no campaign
or new authority. A missing policy stays unknown. Company registry hints, skill
mentions, date and duration expectations are advisory. Preferences without matching
source fields stay recorded for later use. No currency conversion or new scoring model.
Local chat filters the opportunity branch only. No profile facts are inserted into
a public provider prompt. The execution ledgers, held outcomes, approval packages,
hashes, STOP, budget and contact controls continue to use their original owners.

The design favors auditability for small personal profiles. Revisions copy bounded
fact and window sets. Long histories will need retention and pagination design before
multi-user deployment. No destructive cleanup or schema downgrade ships here.
