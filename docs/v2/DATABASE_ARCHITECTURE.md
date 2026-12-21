# Database architecture and migration baseline

PostgreSQL is authoritative. SQLite is not a substitute for advisory locks, concurrent
claims, unique constraints, JSON expressions or transaction recovery. Phase 0 used only
a new memory-backed PostgreSQL 17.12 service, `careerpilot_test`, owner/role `phase0_test`,
loopback port 55436, with the purpose marker `careerpilot-phase0-disposable`.

## Ownership and histories

| Chain / schema | Revisions in order | Owning metadata | Initialization / limits |
| --- | --- | --- | --- |
| canonical `public` | `0001` discovery → `0002` applications → `0003` communications → `0004` shared budgets → `0005` assisted records/intelligence | `app.models.Base` | `alembic.ini`; `Settings.DATABASE_URL`; generic env has no disposable guard, so validate target before invocation |
| local browser | `browser_0001` → `browser_0002` | `BrowserBase`, `MockReceipt` | `browser_alembic.ini`; `BROWSER_TEST_DATABASE_URL`; loopback/local DB allowlist; version table `browser_local.alembic_version` |
| outreach execution | `outreach_0001` → `outreach_0002` | `ExecutionBase` | `outreach_alembic.ini`; `OUTREACH_DATABASE_URL`; only test or dedicated outreach DB; schema-local version table |
| human relay pilot | `pilot_0001` | `PilotBase` | `pilot_alembic.ini`; `PILOT_DATABASE_URL`; test or dedicated pilot DB; `pilot.pilot_alembic_version` |
| planning JSON | created by public `0005`; disposable `product.initialize` can ensure it | `ProductBase` | `dashboard_local.planning_state`, singleton operator row; not a separate Alembic chain |
| application execution | prepared SQL `app_exec_0001` plus exact canonical `0004` bundle | SQL in `config/application_ledger/` | separate restricted roles/control schema; manifest is inert; production runtime separately requires public 0005 |

All four Alembic heads are characterized and upgraded on the disposable database.
The original deployment bundle is intentionally preserved at its reviewed hashes;
it does not describe a fresh public-head-0005 installation by itself. Canonical 0005
adds `inference_records`, ensures planning state and permits `applications.mode=assisted`.
Its downgrade refuses to destroy assisted records or inference accounting. The pilot
downgrade explicitly refuses to destroy its journal. No persistent downgrade/backfill
or production role provisioning was attempted.

## Durable relationships

```mermaid
erDiagram
  CAMPAIGN_BUDGETS ||--o{ BUDGET_BINDINGS : binds
  CAMPAIGN_BUDGETS ||--o{ BUDGET_RESERVATIONS : reserves
  APPLICATIONS ||--o{ APPLICATION_HISTORY : records
  APPLICATIONS ||--o{ APPLICATION_ATTEMPTS : claims
  APPLICATIONS ||--o{ QUEUE_OUTBOX : publishes
  OUTREACH_CAMPAIGNS ||--o{ OUTREACH : governs
  RECRUITER_CONTACTS ||--o{ OUTREACH : addresses
  OUTREACH ||--o{ COMMUNICATION_EVENTS : audits
  OUTREACH ||--o{ COMMUNICATION_OUTBOX : dispatches
  OUTREACH ||--o{ INCOMING_COMMUNICATIONS : associates
```

The diagram shows declared foreign keys, not inferred identity joins. `jobs` is not
the FK parent of `applications`: application identity is retained as `job_key`, URL/hash,
candidate and campaign references. This matters when extracting a canonical opportunity
identity. `queue_inbox`, communication bindings/notifications and inference records have
independent event/cache identities. Outreach execution uses account/contact/company hashes
and JSON-bound approvals; it is not interchangeable with the sandbox communications ledger.

## Concurrency and state

- Job uniqueness is `(source, board, external_id, is_fixture)`; per-board transaction locks
  serialize ingestion. A failed/incomplete source run leaves previous jobs intact.
- Applications have unique candidate/job and candidate/URL bindings. Version checks,
  event locks, history, active claims and package hashes prevent stale/replayed commands.
- Budget work keys are unique within budget/kind. Pending and uncertain reservations count
  against capacity. Resolution is audited; a new date is not permission to forget a hold.
- Outboxes retain intent and publication status; inboxes retain received command hashes and
  conflicts. Publication retries and external send retries are different operations.
- `outreach_execution.operation` retains exact package/approval/MIME association, account,
  contact/company slots, lease/epoch and outcome. Accepted and uncertain records suppress
  duplicate initial enquiries. Follow-ups use parent/sequence identity in the same ledger.
- `PlanningState("operator")` is one versioned JSON row protected by advisory lock
  `710051229`. Keys include saved/dismissed roles, packages/history, preferences/versions,
  assistant chat/documents, cached evaluations, company prospects, contact evidence/window,
  chat operation intents, operational/campaign reports, alerts and follow-up schedules.
  `Workspace.change` replaces the nested assistant projection under this existing lock.
- Inference accounting uses a separate advisory lock and input/model/prompt/schema hashes.
  Raw private prompts are not persisted as a telemetry shortcut. Cache output may still
  be private and belongs inside the same data boundary.

There is no general multi-user workspace ownership or relational conversation/profile
model. JSON relationships must not be silently rewritten during Phase 1. Phase 2 should
introduce one authoritative writer, resumable idempotent migration, unknown-field retention
and tested legacy reads before moving data.

## Declared table and column inventory

The inventory below comes from the five SQLAlchemy metadata collections without opening
any production connection. Nullable columns are marked `?`, primary keys `PK`, and explicit
foreign keys are listed. SQL-only production controls are described separately afterward.

| Table | Columns | Foreign keys / uniqueness / indexes |
| --- | --- | --- |
| `application_attempts` | `id: VARCHAR(36) PK`; `application_id: VARCHAR(36)`; `owner: VARCHAR(16)`; `package_hash: VARCHAR(64)`; `status: VARCHAR(32)`; `claimed_at: TIMESTAMP WITH TIME ZONE`; `lease_until: TIMESTAMP WITH TIME ZONE`; `finished_at: TIMESTAMP WITH TIME ZONE ?`; `error_code: VARCHAR(100) ?`; `evidence: JSON ?` | FK application_id -> applications.id; INDEX ix_application_attempts_application_id(application_id); INDEX uq_unresolved_attempt(application_id) |
| `application_history` | `event_id: VARCHAR(100) PK`; `application_id: VARCHAR(36)`; `fingerprint: VARCHAR(64)`; `actor: VARCHAR(16)`; `action: VARCHAR(32)`; `from_status: VARCHAR(32) ?`; `to_status: VARCHAR(32)`; `version: INTEGER`; `occurred_at: TIMESTAMP WITH TIME ZONE`; `result: JSON` | FK application_id -> applications.id; INDEX ix_application_history_application_id(application_id) |
| `applications` | `id: VARCHAR(36) PK`; `candidate_ref: VARCHAR(100)`; `campaign_ref: VARCHAR(100)`; `job_key: VARCHAR(200)`; `company: VARCHAR(200)`; `title: VARCHAR(500)`; `application_url: TEXT`; `url_hash: VARCHAR(64)`; `mode: VARCHAR(16)`; `owner: VARCHAR(16)`; `status: VARCHAR(32)`; `version: INTEGER`; `package: JSON ?`; `approved_hash: VARCHAR(64) ?`; `blockers: JSON`; `next_action: VARCHAR(100)`; `created_at: TIMESTAMP WITH TIME ZONE`; `updated_at: TIMESTAMP WITH TIME ZONE`; `submitted_at: TIMESTAMP WITH TIME ZONE ?` | CHECK status IN ('discovered','evaluating','eligible','ineligible','needs_information','prepared','approved','processing','submitted','blocked','failed','needs_verification','assessment','interview','rejected','offer','closed'); CHECK version > 0; CHECK owner IN ('bear','careerpilot','manual'); UNIQUE(candidate_ref,url_hash); UNIQUE(candidate_ref,job_key); CHECK mode IN ('sandbox','assisted') |
| `budget_bindings` | `campaign_ref: VARCHAR(100) PK`; `budget_id: VARCHAR(100)` | FK budget_id -> campaign_budgets.id |
| `budget_reservations` | `id: VARCHAR(36) PK`; `budget_id: VARCHAR(100)`; `kind: VARCHAR(32)`; `work_key: VARCHAR(200)`; `owner: VARCHAR(16)`; `local_day: VARCHAR(10)`; `status: VARCHAR(16)`; `created_at: TIMESTAMP WITH TIME ZONE`; `resolved_day: VARCHAR(10) ?`; `history: JSON` | CHECK status IN ('pending','uncertain','confirmed','failed','released'); UNIQUE(budget_id,kind,work_key); CHECK owner IN ('bear','careerpilot','manual'); FK budget_id -> campaign_budgets.id |
| `campaign_budgets` | `id: VARCHAR(100) PK`; `version: INTEGER`; `config: JSON`; `history: JSON` |  |
| `communication_bindings` | `id: VARCHAR(36) PK`; `account: VARCHAR(320)`; `thread_id: VARCHAR(200)`; `sender: VARCHAR(320)`; `application_id: VARCHAR(36)`; `authorization_ref: VARCHAR(100)` | UNIQUE(account,thread_id) |
| `communication_events` | `id: VARCHAR(100) PK`; `outreach_id: VARCHAR(36)`; `fingerprint: VARCHAR(64)`; `details: JSON`; `occurred_at: TIMESTAMP WITH TIME ZONE` | FK outreach_id -> outreach.id; INDEX ix_communication_events_outreach_id(outreach_id) |
| `communication_notifications` | `id: VARCHAR(200) PK`; `payload: JSON`; `status: VARCHAR(16)`; `receipt: JSON ?`; `created_at: TIMESTAMP WITH TIME ZONE` |  |
| `communication_outbox` | `id: VARCHAR(100) PK`; `outreach_id: VARCHAR(36)`; `kind: VARCHAR(16)`; `status: VARCHAR(16)`; `account: VARCHAR(320)`; `recipient: VARCHAR(320)`; `local_day: VARCHAR(10)`; `payload: JSON`; `receipt: JSON ?`; `error: VARCHAR(100) ?`; `created_at: TIMESTAMP WITH TIME ZONE`; `dispatched_at: TIMESTAMP WITH TIME ZONE ?` | FK outreach_id -> outreach.id; INDEX ix_communication_outbox_outreach_id(outreach_id); INDEX uq_account_recipient_send(account,recipient) |
| `discovery_runs` | `id: VARCHAR(36) PK`; `source_id: VARCHAR(64)`; `mode: VARCHAR(16)`; `status: VARCHAR(16)`; `started_at: TIMESTAMP WITH TIME ZONE`; `finished_at: TIMESTAMP WITH TIME ZONE`; `counts: JSON`; `error_code: VARCHAR(64) ?` | INDEX ix_discovery_runs_source_id(source_id) |
| `incoming_communications` | `id: VARCHAR(36) PK`; `account: VARCHAR(320)`; `message_id: VARCHAR(200)`; `thread_id: VARCHAR(200)`; `outreach_id: VARCHAR(36) ?`; `application_id: VARCHAR(36) ?`; `classification: JSON`; `original: JSON`; `received_at: TIMESTAMP WITH TIME ZONE` | UNIQUE(account,message_id); FK outreach_id -> outreach.id |
| `inference_records` | `id: VARCHAR(64) PK`; `provider: VARCHAR(32)`; `model: VARCHAR(160)`; `prompt_version: VARCHAR(80)`; `task: VARCHAR(40)`; `status: VARCHAR(20)`; `created_at: TIMESTAMP WITH TIME ZONE`; `input_tokens: INTEGER`; `output_tokens: INTEGER`; `reserved_microusd: INTEGER`; `actual_microusd: INTEGER ?`; `output: JSON ?`; `latency_ms: INTEGER ?` |  |
| `jobs` | `id: INTEGER PK`; `source: VARCHAR(32)`; `board: VARCHAR(100)`; `external_id: VARCHAR(100)`; `company: VARCHAR(200)`; `title: VARCHAR(500)`; `description: TEXT ?`; `location: TEXT ?`; `work_mode: VARCHAR(32) ?`; `internship_duration: TEXT ?`; `application_deadline: TIMESTAMP WITH TIME ZONE ?`; `published_at: TIMESTAMP WITH TIME ZONE ?`; `application_url: TEXT`; `is_fixture: BOOLEAN`; `discovered_at: TIMESTAMP WITH TIME ZONE`; `last_seen_at: TIMESTAMP WITH TIME ZONE` | UNIQUE(source,board,external_id,is_fixture) |
| `outreach` | `id: VARCHAR(36) PK`; `campaign_id: VARCHAR(100)`; `candidate_ref: VARCHAR(100)`; `contact_id: VARCHAR(36)`; `company_key: VARCHAR(100)`; `owner: VARCHAR(16)`; `status: VARCHAR(32)`; `version: INTEGER`; `content: JSON ?`; `approved_hash: VARCHAR(64) ?`; `draft_id: VARCHAR(200) ?`; `message_id: VARCHAR(200) ?`; `thread_id: VARCHAR(200) ?`; `blocker: VARCHAR(100) ?`; `created_at: TIMESTAMP WITH TIME ZONE`; `updated_at: TIMESTAMP WITH TIME ZONE` | UNIQUE(candidate_ref,contact_id); UNIQUE(candidate_ref,company_key); CHECK owner IN ('bear','careerpilot','manual'); CHECK status IN ('contact_discovered','contact_verified','draft_prepared','approved','sending','sent','delivery_failed','needs_verification','replied','opted_out','closed'); FK campaign_id -> outreach_campaigns.id; FK contact_id -> recruiter_contacts.id |
| `outreach_campaigns` | `id: VARCHAR(100) PK`; `policy: JSON` |  |
| `queue_inbox` | `event_id: VARCHAR(100) PK`; `fingerprint: VARCHAR(64)`; `outcome: VARCHAR(32)`; `error_code: VARCHAR(100) ?`; `received_at: TIMESTAMP WITH TIME ZONE` |  |
| `queue_outbox` | `id: VARCHAR(100) PK`; `application_id: VARCHAR(36)`; `version: INTEGER`; `payload: JSON`; `delivered: BOOLEAN`; `attempts: INTEGER`; `error_code: VARCHAR(100) ?` | FK application_id -> applications.id; INDEX ix_queue_outbox_application_id(application_id) |
| `recruiter_contacts` | `id: VARCHAR(36) PK`; `email: VARCHAR(320)`; `company_key: VARCHAR(100)`; `details: JSON`; `verified: BOOLEAN`; `opted_out: BOOLEAN`; `discovered_at: TIMESTAMP WITH TIME ZONE` | UNIQUE(email) |
| `dashboard_local.planning_state` | `id: VARCHAR(30) PK`; `version: INTEGER`; `data: JSON` |  |
| `browser_local.control` | `id: VARCHAR(32) PK`; `stopped: BOOLEAN`; `generation: INTEGER`; `history: JSON` | CHECK id = 'local-browser' |
| `browser_local.mock_receipts` | `attempt_id: VARCHAR(36) PK`; `application_id: VARCHAR(36)`; `fingerprint: VARCHAR(64)`; `evidence: JSON` | UNIQUE(application_id) |
| `outreach_execution.audit` | `id: VARCHAR(36) PK`; `account: VARCHAR(64)`; `operation_id: VARCHAR(128) ?`; `data: JSON` | INDEX ix_outreach_execution_audit_account(account) |
| `outreach_execution.control` | `account: VARCHAR(64) PK`; `epoch: INTEGER`; `stopped: BOOLEAN`; `data: JSON` |  |
| `outreach_execution.legacy` | `id: VARCHAR(64) PK`; `provider_key: VARCHAR(64) ?`; `account: VARCHAR(64)`; `data: JSON` | UNIQUE(provider_key); INDEX ix_outreach_execution_legacy_account(account) |
| `outreach_execution.operation` | `id: VARCHAR(128) PK`; `slot: VARCHAR(32)`; `account: VARCHAR(64)`; `contact_key: VARCHAR(64)`; `company_key: VARCHAR(64)`; `status: VARCHAR(32)`; `data: JSON` | UNIQUE(slot); UNIQUE(contact_key); UNIQUE(company_key); CHECK slot = 'first-outreach' OR slot ~ '^campaign-[a-f0-9]{23}$'; INDEX ix_outreach_execution_operation_account(account) |
| `pilot.first_application_pilot` | `id: VARCHAR(32) PK`; `version: INTEGER`; `state: JSON` | CHECK id = 'first-application' |
| `pilot.first_application_pilot_events` | `id: VARCHAR(100) PK`; `request_hash: VARCHAR(64)`; `version: INTEGER`; `receipt: JSON` | UNIQUE(version) |

## Prepared SQL-only controls

`config/application_ledger/03_app_exec_0001.sql` defines `application_execution.control`
and its singleton ownership/STOP/legacy-containment state. Restricted grants are prepared
by `04_restricted_access.sql`; read-only and product-0005 grants are separate scripts.
The runtime uses existing application/budget/outbox tables rather than a second application
history. SQL bundle files and hashes were inspected, not applied to a persistent database.

## Migration test boundaries

Fresh upgrades, repeated `upgrade head`, canonical schema comparison and the existing
concurrent/recovery tests run on disposable state. This is not an operator-data migration,
restore rehearsal or multi-user backfill test. Historical irreversible journal downgrades
remain deliberately unavailable. Future migration tests must retain accepted receipts,
uncertain holds and the original authoritative writer.

## Phase 2 additive branch

The four heads above are unchanged. The explicit disposable-only
profiles_alembic.ini branch at candidate_0001 requires the public 0005 head.
Its independent version table and all nine new tables are in candidate_local.
See the [ER diagram and key boundaries](PROFILE_ARCHITECTURE.md) and
[backfill and disable procedure](MIGRATION_GUIDE.md). The historical JSON and
immutable document references remain readable. No application ledger is copied.

## R2A · Isolated local binds

The optional host uses a separate prebound database for each account and workspace pair. A workspace-authority row in the existing planning table binds a fresh marked disposable database to one full owner digest. No new schema history or persistent backfill. Existing operator databases are excluded from member setup. See [ownership and rollback](R2A_WORKSPACE_OWNERSHIP.md).
