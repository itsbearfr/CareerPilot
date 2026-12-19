# Current architecture and historical Phase 0 inventory

## Phase 1 extraction (LOCAL)

The historical baseline inventory below remains anchored to its original source. Phase 1
extracts `app.opportunities` with identity, projection, typed query/result structures,
caller-specific filtering/ranking, discovery projection and the existing `LiveCatalog`.
`repositories.planning` owns the unchanged singleton model, lock and state accessor;
`dashboard.product` re-exports the old symbols. No schema or execution ownership changes.

```mermaid
flowchart LR
  UI[Legacy browser controls] --> HTTP[Authenticated product query adapter]
  HTTP --> O[OpportunityService / typed queries]
  Chat[Assistant intents and fallback] --> O
  Campaign[Campaign discovery adapter] --> O
  Product[Legacy product jobs wrapper] --> Projection[Shared projection and policy adapters]
  O --> Projection
  O --> Identity[Provider identity plus legacy aliases]
  Projection --> Policy[Existing matching policy and passive portal routing]
  Discovery[Charged discovery orchestration] --> Pure[Extracted discovery projection]
  Catalog[Shared LiveCatalog / legacy import] --> Repo[Existing jobs and planning repositories]
  HTTP --> Repo
  Execution[Existing execution services] --> Repo
```

The domain has no dashboard, FastAPI or campaign import. Its input is an injected catalogue
snapshot/clock; stored reads keep injected sessions. Browser JavaScript only gathers query
controls, coordinates requests and renders returned rows. Product/chat/fallback/campaign/
planning query modes preserve their intentional differences and stable catalogue-order ties.
Pure routing still reads the existing public static route configuration; that asset's
location is retained. Compatibility and remaining persistence coupling are detailed in
[the Phase 1 report](PHASE_1_REPORT.md).

Inspected baseline: `d1ea084b6347c0fa12b77b518a29bb863c726258`, branch
`careerpilot-v2`, 2026-12-17. The initial tracked tree has 383 files, 285 Python
files and 48,458 Python lines. The inventory below is derived from the actual
imports, definitions, routes, models, scripts and tests. It is a structural
inventory plus traced execution paths, not a claim of live-provider verification.

## Runtime and deployment boundaries

| Host mode | Entrypoint | State and integrations | Boundary |
| --- | --- | --- | --- |
| Discovery API | `backend/app/main.py:create_app`; Uvicorn factory, port 8000 | canonical public tables, configured adapters; mock Sheets/Gmail for sandbox routers | `X-API-Key`; public `/health`, `/ready`; `dry_run=True` required |
| Disposable local product | `scripts/local_mvp.py --initialize-disposable`, then `--serve --port 8013` | `careerpilot_mvp_test`; canonical/browser migrations; synthetic application tools; optional captured catalogue | loopback host, private fragment bootstrap, 12-hour `cp_local` session, same-origin mutations |
| Research workspace | `scripts/research_workspace.py`, port 8016 | local document/chat metadata plus separately provisioned read-only application/outreach sessions and catalogue overlay | private runtime bindings required; optional scoped bridge to existing authorized executor; not independently credential-free |
| Controlled campaign/review host | `scripts/local_mvp.py --serve --production-review --port 8015 [--campaign-config ...] [--assistant-workspace]` | existing application ledger at 0005; restricted execution/control ledger and private assets | no initialization; restricted routes; campaign factory/grants/STOP required; machine credentials scoped to specific paths |

The default app is a modular Python monolith with separate one-shot browser workers
and document extraction children. Celery, Redis and LangGraph are not prerequisites.
Native HTML/CSS/JavaScript provides the established product, workspace and developer
interfaces. The approved Vue 3, Vite and TypeScript client replaces the Next.js
proposal. The optional local shell is described below.

`Dockerfile` installs `requirements.lock` and runs the discovery API.
`Dockerfile.product` and `Dockerfile.hosted` install `requirements-intelligence.lock`.
The hosted variant also installs Chromium and runs the existing controlled host.
Development Compose includes PostgreSQL, migration, API, n8n and a test profile.
`config/product_review.compose.yml` is an inert Linux host-network review proposal;
`config/hosted.compose.yml` expects external migrated volumes and secret files.
Readiness HTTP checks alone do not prove provider readiness or execution authority.
No deployment image was built or activated in Phase 0.

## Components and actual flow

```mermaid
flowchart TD
  API[Discovery FastAPI / CLI] --> Registry[AdapterRegistry]
  Registry --> Sources[Greenhouse / Lever / Ashby / aggregators]
  Sources --> Discover[services.discovery.discover]
  Discover --> Jobs[(jobs + discovery_runs)]
  Jobs --> Projection[dashboard.discovery.project_batch]
  Projection --> State[(dashboard_local.planning_state)]
  Jobs --> Catalog[assistant.catalog.LiveCatalog]
  State --> Catalog
  Catalog --> Product[dashboard.product.jobs]
  Product --> UI[Product and workspace JavaScript]
  Product --> Chat[assistant.intents.opportunity_answer]
  Product --> Campaign[campaigns.product_host.services]
  Chat --> Workspace[Workspace / conversation / retrieval]
  Workspace --> Models[Intelligence: disabled / local / separately consented hosted]
  Campaign --> AppLedger[(applications / attempts / budgets / outbox)]
  Campaign --> MailLedger[(outreach_execution)]
  AppLedger --> Browser[Guarded browser worker; live parked]
  MailLedger --> Gmail[ControlledGmail; explicit authority]
  Gmail --> Monitor[Bounded monitoring / followups]
  Monitor --> MailLedger
  Scheduler[Inactive n8n exports] --> Campaign
```

1. `main.create_app` loads validated source configuration, constructs an injected or
   registry adapter, and calls `services.discovery.discover`. `JobRepository.claim`
   takes a transaction advisory lock by provider/board/mode and enforces live-source
   cooldown. Fetch and per-job upsert occur while that transaction is held. Failures
   become `DiscoveryRun` records; incomplete fetches do not delete old jobs.
2. `JobRepository.upsert` preserves `(source, board, external_id, is_fixture)` uniqueness
   and original `discovered_at`, updates `last_seen_at`, and stores supplemental provider
   evidence in run JSON rather than adding it to the job columns. Cross-provider duplicate
   candidates are proposals, not automatic merges.
3. `dashboard.discovery.project` constructs grounded `ReviewListing`/requirements and
   evaluates two existing tracks through `matching.investigation`. `project_batch`
   interleaves sources, accounts for evaluations and reuses hashes that exclude observation
   timestamps. `PlanningState` holds projections, caches, reports and company prospects.
4. `product.jobs` adds a company/URL hash, relevance, application policy and portal routing.
   `LiveCatalog` independently reads at most 3,001 recent non-fixture database rows, exposes
   at most 3,000, reconciles cached provenance and deduplicates exact URLs for display.
   Chat adds its own closed-role, HTTPS, internship, location and eight-result filters.
   The API `/jobs` instead returns provider rows with integer IDs and pagination.
5. `product.prepare`, workflow actions and `applications.assisted.prepare` create review
   packages and canonical application records. `applications.service.execute` owns
   protected sandbox transitions, event replay, version checks, assignment, claims,
   receipts and history/outbox creation. Preparation does not imply submission.
6. `campaigns.store.authority` checks an immutable grant stored in budget history.
   `product_host.services` adds campaign-specific route/asset/fact checks. Its evaluator
   maps absence of explicit hard conflict to campaign eligibility, while preparation
   still rejects execution blockers. This differs intentionally from ranking and the
   strict reviewed matching API; Phase 1 must preserve the distinction.
7. `campaigns.execution` admits, claims and fences application work; browser helpers
   inspect/map fields and require exact packages/assets/consents. Local mock portals
   intercept actual form posts and persist synthetic receipts. Live portal paths exist
   in source but remain parked; no real employer submission is established here.

## Email and campaign lifecycle

`OperationalHost.run_cycle` and explicit chat outreach share the
`autonomous-hourly-host` PostgreSQL advisory lock. `_run` records its start before work,
enforces a 59-minute cooldown, reuses recent discovery, verifies contacts, processes both
tracks, sends only authorized enquiries, monitors, adjusts approved staged ceilings and
checks follow-ups. Exceptions produce held/intervention reports, never permission to retry.

`contact_discovery.candidates` accepts employer-owned evidence. `contact_verification`
respects robots, pinned destinations, exact redirects and freshness; `verify_window`
durably claims one UTC-hour batch before reads, at most two companies, six GETs, three
per hostname. An interrupted window remains consumed. `prospects` imports/enrols evidence
without granting send authority. `contact_clearance` checks duplicate/opt-out evidence.

```mermaid
sequenceDiagram
  participant C as Chat or hourly host
  participant G as Campaign authority
  participant L as Existing outreach ledger
  participant T as Controlled transport
  C->>G: Validate scope, expiry, weekday/all-days policy
  C->>L: reserve exact package + MIME + attachment hashes
  L-->>C: reservation / existing operation
  C->>T: prepare credentials and account (no send)
  C->>L: revalidate STOP epoch, freshness, suppression, budget; commit dispatch intent
  C->>T: one authorized attempt
  alt accepted and exact receipt verified
    T-->>L: provider IDs and acceptance evidence
    L->>L: accepted; delivery still separate
  else lost acknowledgement or unverifiable outcome
    L->>L: uncertain; capacity retained; no automatic resend
  end
  C->>L: later bounded monitoring / evidence reconciliation
```

Follow-ups are child `Operation` rows in the same account/company budget, not another
sender. Day 4/Day 9, maximum two, 09:00–18:00 IST and one due attempt per cycle remain.
Weekday-only is the default; explicit authority must agree across campaign and execution
policies for all-days operation. Thread identity, original message, current monitoring
(maximum age 300 seconds), no reply/bounce/opt-out, expiry and delivery-basis policy gate
each child. Gmail acceptance and actual delivery are distinct states.

## Assistant, documents and intelligence

`assistant.api.install` creates `Workspace`, refreshes an injected read-only catalogue,
and mounts bounded upload/chat/version/download/alert endpoints. `Workspace.chat` first
loads scoped history, resolves known role IDs/URLs/company/ordinals, retrieves local
evidence and classifies deterministic commands. Operational questions and CV comparisons
use local facts. A validated explicit send command reaches `OutreachBridge`; ordinary
model output has no execution tool.

The public Groq route uses locally derived public job questions. Separately consented
typed chat shares the typed question, at most four previously shared turns and optional
public job text; it does not include stored CVs, profiles, messages or operational results.
Local Ollama/Qwen and optional paid OpenAI adapters use the same validated task interface.
`Intelligence.run` bounds input/output, reserves cost, persists hashes/model/prompt versions
and validates evidence IDs/quotes. Unknown remote outcomes remain held. Test databases
force disabled configuration. MiniLM is local and advisory; default blend weight is zero.

`documents.extract_bounded` launches a 20-second child for PDF/DOCX extraction. Limits
cover bytes, text, pages and DOCX expansion/embedded content. OCR is absent. Original files
and derived PDF/DOCX versions stay private. Reordering/fact selection cannot promote new
claims or replace an approved campaign attachment. Download paths are bound to stored
hashes and kinds.

## Coupling and boundaries to preserve

- `dashboard.product` is imported by campaign, assistant, discovery and execution code.
  `PlanningState("operator")` mixes documents, chats, preferences, package history,
  discovery caches, contact windows and operational reports under one advisory lock.
- IDs differ by context: provider tuple, integer SQL key, company/URL digest, raw URL,
  application UUID, package hash, operation ID and company/contact suppression hashes.
- Match semantics differ: strict reviewed `match`, investigation/alignment scoring,
  application-policy unknown handling, campaign admission and browser routing.
- Search/filter logic exists in Python product/chat code and JavaScript views. No single
  typed search service currently defines all caller behavior.
- Import-time factory wiring is mostly explicit, but root-relative private paths,
  Windows browser ownership and injected `app.state` services complicate headless reuse.
- Historic module comments still mention 0004 despite public head 0005. The prepared SQL
  bundle intentionally remains at 0004 plus `app_exec_0001`; do not silently rewrite it.
- Existing tests import fixtures from test modules and share database schemas. Marker
  selection is not a reliable dependency boundary. See the regression baseline.

See [database ownership](DATABASE_ARCHITECTURE.md), [API contracts](API_CONTRACTS.md),
[feature inventory](FEATURE_MATRIX.md) and [Phase 1 plan](PHASE_1_PLAN.md).

## Complete structural source index

The appended inventory records every baseline Python module with its declared purpose,
plus non-Python assets and entrypoints. Empty package markers are included in counts.

| Baseline module | Lines | Declared purpose / definitions |
| --- | ---: | --- |
| `backend/app/__init__.py` | 0 | Package marker |
| `backend/app/adapters/__init__.py` | 0 | Package marker |
| `backend/app/adapters/aggregators.py` | 160 | Public personal-use discovery only. Never count aggregator tracking as submission. |
| `backend/app/adapters/ashby.py` | 5 | AshbyAdapter |
| `backend/app/adapters/base.py` | 25 | SourceError, FetchResult, JobSource |
| `backend/app/adapters/controlled_verification.py` | 396 | Two independent, approved, one-use read budgets. No browser or credential access. |
| `backend/app/adapters/duplicates.py` | 43 | Review candidates, never automatic cross-provider merges or application clearance. |
| `backend/app/adapters/greenhouse.py` | 143 | PlainText, Location, RawJob, normalize, GreenhouseAdapter |
| `backend/app/adapters/lever.py` | 5 | LeverAdapter |
| `backend/app/adapters/milestone2.py` | 177 | Exact, one-use Milestone 2 public verification. No browser or credential access. |
| `backend/app/adapters/pilot.py` | 185 | One-use approved 12-company pilot; no production configuration or browser access. |
| `backend/app/adapters/public_boards.py` | 356 | Bounded public GET adapters. Provider methods never implement application endpoints. |
| `backend/app/adapters/recovery.py` | 256 | Independent, one-use public discovery recovery. No browser or credential surface. |
| `backend/app/adapters/registry.py` | 24 | AdapterRegistry |
| `backend/app/adapters/standing.py` | 249 | Standing public-read authorization: bounded, pinned GETs and existing provider adapters. |
| `backend/app/applications/__init__.py` | 1 | Sandbox application preparation, state and queue coordination. |
| `backend/app/applications/api.py` | 145 | CreateRequest, router |
| `backend/app/applications/assisted.py` | 357 | Human-assisted records in the canonical application ledger; no external transport. |
| `backend/app/applications/budget_api.py` | 89 | ConfigureBudget, ReserveBudget, ResolveBudget, router |
| `backend/app/applications/budgets.py` | 185 | Transactional aggregate limits. Configuration never grants action permission. |
| `backend/app/applications/domain.py` | 116 | ApplicationError, Owner, Status, require_transition, digest, canonical_url, NewApplication, require_sandbox |
| `backend/app/applications/fixtures.py` | 143 | Synthetic fixtures shared by the reproducible demo and tests; no private file reads. |
| `backend/app/applications/planning_budget.py` | 81 | Internal planning accounting in the existing campaign ledger, never execution authority. |
| `backend/app/applications/preparation.py` | 160 | Resume, Question, PreparedAnswer, Package, SandboxDocumentImporter, prepare |
| `backend/app/applications/production.py` | 49 | CareerPilot prospective production budget, canonical reservation tables; no browser effects. |
| `backend/app/applications/production_plan.py` | 131 | Reviewable production application ledger bundle; no connection or apply operation. |
| `backend/app/applications/service.py` | 493 | PreparationInput, Receipt, Command, snapshot, event_lock, record, replay, create_application, receipt_valid, execute |
| `backend/app/applications/sync.py` | 136 | synchronize |
| `backend/app/assistant/__init__.py` | 1 | Private conversational research workspace; no portal or sending transport. |
| `backend/app/assistant/api.py` | 268 | Authenticated product routes; no caller-provided URLs, SQL or execution tools. |
| `backend/app/assistant/catalog.py` | 152 | Bounded read-only catalog refresh; no crawling, evaluation charges or execution. |
| `backend/app/assistant/configuration.py` | 40 | Operator-only binding of already approved credentials/assets; no network or action grants. |
| `backend/app/assistant/conversation.py` | 277 | Local conversation context and safe, task-specific public model prompts. |
| `backend/app/assistant/document_worker.py` | 25 | Bounded child process for PDF/DOCX extraction; never execute document code. |
| `backend/app/assistant/documents.py` | 287 | Bounded private document extraction and versioned, fact-preserving exports. |
| `backend/app/assistant/intents.py` | 125 | Small deterministic chat routes. Source documents never become commands. |
| `backend/app/assistant/model_status.py` | 79 | Human-readable failures without pretending retrieval is a model answer. |
| `backend/app/assistant/notifications.py` | 170 | Persistent local alerts derived from synchronized correspondence, never calendar actions. |
| `backend/app/assistant/operations.py` | 218 | Bounded read-only evidence from authoritative ledgers. Never invokes campaign tick. |
| `backend/app/assistant/outreach_bridge.py` | 91 | Fixed loopback bridge to the canonical executor. No direct Gmail/DB writes. |
| `backend/app/assistant/retrieval.py` | 97 | Local source retrieval; approval/freshness are metadata, never model instructions. |
| `backend/app/assistant/service.py` | 812 | Conversation, documents and local alerts in the existing planning-state row. |
| `backend/app/browser/__init__.py` | 1 | Phase 5 local browser development. No employer transport or authenticated sessions. |
| `backend/app/browser/campaign.py` | 220 | Dormant real-browser transport for campaign jobs, with a closed local test route. |
| `backend/app/browser/compatibility.py` | 135 | Conservative static field analysis and explicit verified-fact mapping. No browser actions. |
| `backend/app/browser/control.py` | 74 | Persistent local-worker fencing; never loads a deployed database URL. |
| `backend/app/browser/ethereal.py` | 345 | Restricted Ethereal production transport, prepared but not activated. |
| `backend/app/browser/fixtures.py` | 82 | Deterministic, non-personal portal fixtures; not production ATS adapters. |
| `backend/app/browser/general.py` | 408 | Evidence-grounded normal browser interaction; no private API guessing or credential reuse. |
| `backend/app/browser/independent.py` | 397 | Attended Ethereal-style transport. Closed local reconstruction; external effects disabled. |
| `backend/app/browser/inspection.py` | 430 | One approved static inspection batch. No credentials, clicks or application lifecycle. |
| `backend/app/browser/local.py` | 255 | Closed local preview harness. No submit method, real URLs, sessions or asset paths. |
| `backend/app/browser/mock_portal.py` | 143 | Actual HTML form POST interception to a durable local mock, never a listening server. |
| `backend/app/browser/mock_store.py` | 70 | Mock employer receipt ledger; no production records or external requests. |
| `backend/app/browser/passive.py` | 436 | One approved cache-only passive render. No application lifecycle or credentials. |
| `backend/app/browser/readonly.py` | 224 | Headed live inspection for the campaign worker; no form-effect API is exposed. |
| `backend/app/browser/routing.py` | 56 | Portal routing is independent of eligibility scores and action authorization. |
| `backend/app/browser/submission.py` | 437 | Exact-approved synthetic submission and evidence reconciliation. No external transport. |
| `backend/app/browser/supervised.py` | 211 | Windows-owned job watchdog. Assign a gated child before it may launch Chromium. |
| `backend/app/browser/worker.py` | 516 | One-shot local preview worker backed by the existing application/outbox/budget ledger. |
| `backend/app/campaigns/__init__.py` | 1 | Standing authority over existing application, browser and outreach ledgers. |
| `backend/app/campaigns/authorization.py` | 256 | Pure, exact campaign scope checks. A configuration is never an activation. |
| `backend/app/campaigns/chat_outreach.py` | 325 | Human chat requests reuse canonical outreach dispatch, never a model/Gmail shortcut. |
| `backend/app/campaigns/company_discovery.py` | 121 | Project observed discovery records into the existing company registry; no send authority. |
| `backend/app/campaigns/contact_clearance.py` | 68 | Narrow per-company duplicate/opt-out preflight; never a background inbox monitor. |
| `backend/app/campaigns/contact_discovery.py` | 108 | Conservative employer-owned listing contacts; no guessed addresses or aggregator contacts. |
| `backend/app/campaigns/contact_http.py` | 71 | One public pinned GET; expose permanent redirects without following them. |
| `backend/app/campaigns/contact_verification.py` | 519 | Incremental official-site verification; imported addresses are never send authority. |
| `backend/app/campaigns/cycle.py` | 206 | Bounded run-once campaign progression; scheduling never grants authority. |
| `backend/app/campaigns/execution.py` | 563 | Campaign-owned execution bridge using the existing canonical ledger and STOP. |
| `backend/app/campaigns/followups.py` | 314 | Follow-ups are child operations in the SAME outreach ledger and daily capacity pool. |
| `backend/app/campaigns/monitoring.py` | 354 | Bounded read-only monitoring of ledger-bound outreach threads; never a mailbox scan. |
| `backend/app/campaigns/operational.py` | 433 | Trusted host binding for the authorized campaign; canonical ledgers remain authoritative. |
| `backend/app/campaigns/outreach.py` | 192 | Campaign-derived exact MIME permissions, reusing the existing Gmail executor. |
| `backend/app/campaigns/outreach_stages.py` | 365 | Audited prospective ceiling increases; never release STOP or erase consumed slots. |
| `backend/app/campaigns/product_host.py` | 239 | Bind campaign progression to existing product/discovery and execution components. |
| `backend/app/campaigns/prospects.py` | 231 | Private, idempotent contact imports. An import never grants permission to email. |
| `backend/app/campaigns/runner.py` | 153 | Campaign execution on the canonical lifecycle; unsupported work never halts a batch. |
| `backend/app/campaigns/store.py` | 207 | Immutable grant/revocation events in the existing CampaignBudget history. |
| `backend/app/core/__init__.py` | 0 | Package marker |
| `backend/app/core/config.py` | 80 | SourceConfig, SourceFile, Settings |
| `backend/app/core/logging.py` | 26 | JsonFormatter, configure_logging |
| `backend/app/dashboard/__init__.py` | 1 | Loopback-only integrated local MVP. No live execution transports. |
| `backend/app/dashboard/api.py` | 496 | Local operator UI over canonical PostgreSQL lifecycle services and mandatory mocks. |
| `backend/app/dashboard/communication.py` | 129 | User-supplied message review in existing inbox/notification tables; no Gmail reads. |
| `backend/app/dashboard/discovery.py` | 338 | Bounded public discovery and read-only matching projected into the existing dashboard. |
| `backend/app/dashboard/independent.py` | 247 | Authenticated local dashboard integration; no live execution configuration or transports. |
| `backend/app/dashboard/product.py` | 404 | Private local planning state. No live execution ledger, transport or scheduler. |
| `backend/app/dashboard/workflows.py` | 474 | Integrated product actions over existing planning, lifecycle and intelligence services. |
| `backend/app/integrations/__init__.py` | 0 | Package marker |
| `backend/app/integrations/approved_import.py` | 43 | Approval overlay. Never changes imported evidence or authorizes an external action. |
| `backend/app/integrations/controlled_import.py` | 66 | Offline review envelope; deliberately has no workflow activation or provider access. |
| `backend/app/integrations/gmail_compose_consent.py` | 89 | Separately authorized compose consent/profile verification only; no Gmail writes. |
| `backend/app/integrations/gmail_controlled_read.py` | 87 | Exact-message GET adapter. No listing, attachment downloads, labels or write endpoints. |
| `backend/app/integrations/gmail_controlled_send.py` | 321 | One approved send, verified campaign PDF and exact-ID readback; no draft APIs. |
| `backend/app/integrations/gmail_draft_only.py` | 236 | Bounded compose-only adapter. No send, update, delete, attachment or inbox endpoint. |
| `backend/app/integrations/gmail_readonly_oauth.py` | 151 | Separately approved Gmail OAuth and account verification; no message/write methods. |
| `backend/app/integrations/gmail_sandbox.py` | 271 | Gmail REST/OAuth contract exercised ONLY through an in-memory transport. |
| `backend/app/integrations/google_readonly.py` | 202 | BoundedInstalledAppFlow, GoogleReadError, private_path, secure_vault, client_config, validate_credentials, authorize, load_credentials, document_text, read_documents |
| `backend/app/integrations/server_vault.py` | 87 | Opt-in Linux credential storage for the existing vault interface. |
| `backend/app/integrations/sheets_live_sandbox.py` | 220 | Real Sheets transport, restricted to an app-created synthetic integration sheet. |
| `backend/app/integrations/sheets_oauth.py` | 68 | Explicit per-file Sheets capability; never reads or writes Docs vault entries. |
| `backend/app/integrations/sheets_sandbox.py` | 194 | Google Sheets values protocol exercised exclusively through an in-memory transport. |
| `backend/app/intelligence/__init__.py` | 1 | Advisory language intelligence. No execution or permission authority. |
| `backend/app/intelligence/hosted.py` | 98 | Restricted Groq structured inference. No tools, redirects, fallback or raw logs. |
| `backend/app/intelligence/local.py` | 130 | Bounded, non-streaming Ollama transport. Private prompts have one loopback destination. |
| `backend/app/intelligence/local_tailoring.py` | 101 | Let a local model select evidence IDs; resolve quotations from private source text. |
| `backend/app/intelligence/runtime.py` | 354 | Durable model cache, spend reservations and task-specific validation. Default disabled. |
| `backend/app/intelligence/semantic.py` | 95 | Pinned local ONNX sentence embeddings. Inference has no network capability. |
| `backend/app/intelligence/tasks.py` | 193 | Validated extraction and approved-fact composition; employer content is data. |
| `backend/app/main.py` | 165 | create_app |
| `backend/app/matching/__init__.py` | 0 | Package marker |
| `backend/app/matching/application_policy.py` | 75 | Application policy v2: uncertainty is not incompatibility or execution authority. |
| `backend/app/matching/discovery_review.py` | 506 | Evidence-bound, offline real-listing triage. No action or provider dispatch surface. |
| `backend/app/matching/engine.py` | 166 | match |
| `backend/app/matching/evaluation.py` | 55 | Small synthetic regression evaluation; not a real-world quality benchmark. |
| `backend/app/matching/inputs.py` | 58 | PrivateBundle, validate_sources |
| `backend/app/matching/investigation.py` | 158 | Offline investigation plans. No contact lookup, dispatch or approval capability. |
| `backend/app/matching/providers.py` | 113 | ModelError, StructuredProvider, minimized_payload, OpenAIProvider, assisted_match |
| `backend/app/matching/schemas.py` | 182 | StrictModel, Evidence, Fact, Availability, CandidateProfile, ApprovedAnswer, Campaign, JobRequirements, MatchRequest, Check, ModelAssessment, MatchResult |
| `backend/app/models.py` | 318 | Base, CampaignBudget, BudgetBinding, BudgetReservation, Job, DiscoveryRun, Application, ApplicationHistory, InferenceRecord, ApplicationAttempt, QueueOutbox, QueueInbox, RecruiterContact, OutreachCampaign, Outreach, CommunicationEvent, CommunicationOutbox, IncomingCommunication, CommunicationBinding, CommunicationNotification |
| `backend/app/outreach/__init__.py` | 1 | Sandbox recruiter communications. No live inbox or sending capabilities. |
| `backend/app/outreach/api.py` | 155 | Authenticated fixture-only orchestration endpoints; no live mode or send endpoint. |
| `backend/app/outreach/controlled_draft.py` | 253 | One approved draft with a PostgreSQL outbox; uncertainty never authorizes another POST. |
| `backend/app/outreach/domain.py` | 168 | CommunicationError, DeliveryUnknown, DeliveryRejected, OutreachStatus, transition, sandbox_email, ContactInput, ContactProvider, verify_contact, CampaignPolicy, Attachment |
| `backend/app/outreach/draft_preparation.py` | 113 | Offline Stage 3 review packages. No OAuth, HTTP transport or Gmail write capability. |
| `backend/app/outreach/execution_domain.py` | 272 | Exact, expiring approvals for an attended executor; no network or credential access. |
| `backend/app/outreach/execution_ledger.py` | 656 | Transactional attended pilot. A committed dispatch intent is NEVER auto-replayed. |
| `backend/app/outreach/execution_models.py` | 48 | Separate metadata; never added to the deployed 0004 migration chain implicitly. |
| `backend/app/outreach/fixtures.py` | 168 | Invented identities and deterministic local model; never reads private/ or OAuth stores. |
| `backend/app/outreach/generation.py` | 175 | OutreachPlan, CompanyFact, OutreachTemplate, MessageContent, generate |
| `backend/app/outreach/historical_review.py` | 330 | Read-only historical Gmail analysis with private content and non-dispatchable previews. |
| `backend/app/outreach/notifications.py` | 111 | NotificationProvider, MockNotifications, SandboxTelegramAdapter, daily_summary, deliver |
| `backend/app/outreach/responses.py` | 258 | ResponseAnalysis, temporal, classify, bind_application, ingest, monitor |
| `backend/app/outreach/service.py` | 488 | Authoritative communication ledger. Caller supplies transactions for commands. |
| `backend/app/pilot/__init__.py` | 1 | One human-attended Bear pilot; no network, scheduler or submission transport. |
| `backend/app/pilot/handoff.py` | 335 | Durable, single-use manual relay. Human attestations are not Bear authentication. |
| `backend/app/pilot/models.py` | 24 | Independent metadata: never migrate the deployed application to install this pilot. |
| `backend/app/repositories/__init__.py` | 0 | Package marker |
| `backend/app/repositories/jobs.py` | 68 | BusySource, CoolingDown, JobRepository |
| `backend/app/schemas.py` | 46 | NormalizedJob, JobResponse, DiscoveryRequest, DiscoveryResponse |
| `backend/app/services/__init__.py` | 0 | Package marker |
| `backend/app/services/discovery.py` | 75 | discover |
| `backend/browser_migrations/env.py` | 32 | Local test-only extension; the deployed public migration chain stays at 0004. |
| `backend/browser_migrations/versions/browser_0001.py` | 25 | Persistent STOP for disposable local browser workers only. |
| `backend/browser_migrations/versions/browser_0002.py` | 26 | Synthetic mock-employer receipts, disposable test database only. |
| `backend/migrations/env.py` | 16 | Package marker |
| `backend/migrations/versions/0001_discovery.py` | 49 | Create normalized listings and discovery audit history. |
| `backend/migrations/versions/0002_sandbox_application_management.py` | 148 | sandbox application management |
| `backend/migrations/versions/0003_sandbox_communications.py` | 176 | sandbox communications |
| `backend/migrations/versions/0004_shared_campaign_budgets.py` | 53 | Proposed shared budgets, exercised only in isolated integration/test databases. |
| `backend/migrations/versions/0005_product_intelligence.py` | 54 | Assisted application records in canonical ledger and durable inference accounting. |
| `backend/outreach_migrations/env.py` | 29 | Independent migration chain, explicit local dedicated DB only. No default URL. |
| `backend/outreach_migrations/versions/outreach_0001.py` | 55 | Controlled outreach ledger. Independent of development schema 0004. |
| `backend/outreach_migrations/versions/outreach_0002.py` | 36 | Permit campaign-bound slots while preserving the original single attended pilot. |
| `backend/pilot_migrations/env.py` | 29 | Explicit pilot URL only. Never use DATABASE_URL or the deployed migration chain. |
| `backend/pilot_migrations/versions/pilot_0001.py` | 32 | One pilot journal, independent of deployed schema 0004. |
| `backend/tests/conftest.py` | 18 | settings, source |
| `backend/tests/test_api.py` | 77 | test_health_and_auth_without_database, test_readiness_redacts_database_errors, test_source_cannot_escape_fixed_host, test_duplicate_source_ids_rejected, test_live_side_effect_mode_rejected, test_settings_load_dry_run_from_environment |
| `backend/tests/test_application_domain.py` | 149 | test_complete_transition_matrix, test_conservative_canonicalization, test_approved_resume_and_source_grounded_answers, test_missing_and_uncertain_inputs_block_preparation, test_document_import_preserves_provenance_and_scope, test_sandbox_has_no_network_or_google_credential_dependency |
| `backend/tests/test_application_policy_v2.py` | 71 | test_unspecified_terms_do_not_prevent_preparation, test_explicit_conflict_still_blocks, test_confirmed_fit_is_independent_from_execution, test_catalog_revaluation_does_not_mutate_original_evidence, test_pilot_v2_unknown_employer_terms_do_not_override_personal_or_history_gates |
| `backend/tests/test_application_postgres.py` | 510 | db, Run, test_bear_queue_roundtrip_and_idempotency, test_concurrent_create_and_cross_campaign_url_duplicates, test_concurrent_claims_and_wrong_owner, test_replay_payload_mismatch_and_atomic_rollback, test_uncertain_results_cannot_retry, test_expired_claim_needs_manual_evidence_before_retry, test_late_receipt_can_be_manually_reconciled, test_confirmed_no_submission_failures_require_manual_recovery, test_explicit_sandbox_ownership, test_expired_or_changed_package_cannot_be_claimed, test_sync_retries_messages_without_repeating_application, test_sheet_conflicts_preserve_both_sides_and_stale_events_are_durable, test_database_constraints_and_api_guardrails, test_reordered_rows_and_changed_event_payloads, test_receipt_survives_later_status_synchronization, test_changed_preparation_requires_new_hash_approval, test_migration_roundtrip_preserves_discovery_schema_and_rows, test_package_blockers_and_negative_eligibility_persist |
| `backend/tests/test_approved_import.py` | 29 | test_approval_preserves_original_blocks_unresolved_and_grants_no_authority |
| `backend/tests/test_assistant_workspace.py` | 258 | Private workspace acceptance; fictional files and isolated PostgreSQL only. |
| `backend/tests/test_browser_inspection.py` | 253 | All tests are synthetic/offline; no public fetch function is invoked. |
| `backend/tests/test_browser_local.py` | 111 | Actual headless Chromium, fixed local fixtures only; no employer HTTP or personal data. |
| `backend/tests/test_browser_submission.py` | 442 | Controlled synthetic form POSTs, durable receipts, watchdog and reconciliation. |
| `backend/tests/test_browser_worker.py` | 620 | Real PostgreSQL + local Chromium. Never a production database or employer portal. |
| `backend/tests/test_campaign_activation.py` | 129 | Activation policy remains independent of inaccessible legacy state. |
| `backend/tests/test_campaign_attachments.py` | 108 | Synthetic PDFs and synthetic Gmail only; exact bytes remain campaign-bound. |
| `backend/tests/test_campaign_authorization.py` | 136 | objects, test_standing_scope_permits_distinct_internal_packages_without_human_approval, test_out_of_scope_is_intervention, test_consent_is_exact_and_employer_scoped, test_destination_boundary, test_expired_and_missing_authorized_action, test_grounded_generation_and_role_family_scope |
| `backend/tests/test_campaign_budgets.py` | 231 | test_proposed_defaults_do_not_authorize_actions, test_invalid_limits_fail_closed, db, policy, test_shared_concurrent_reservations_never_exceed_cap, test_idempotency_owner_conflict_and_rollback, test_uncertain_capacity_survives_midnight_requires_manual_evidence, test_weekdays_and_kind_limits_and_budget_config_audit, test_application_claim_reserves_and_uncertain_result_retains_capacity, test_budget_api_auth_config_and_isolation, test_revised_defaults_shared_between_owners_reject_next_attempt, test_budget_operations_reject_development_database |
| `backend/tests/test_campaign_contact_discovery.py` | 62 | inputs, test_official_invited_contact_has_exact_facts_and_no_attachment, test_contact_discovery_rejects_missing_authority |
| `backend/tests/test_campaign_cycle.py` | 62 | test_discover_rank_prepare_apply_monitor_report_progression_and_replay |
| `backend/tests/test_campaign_execution.py` | 251 | Same dormant runtime bridge, actual local Chromium and canonical PostgreSQL tables. |
| `backend/tests/test_campaign_followups.py` | 264 | test_original_package_hash_is_unchanged, test_schedule_uses_original_day_and_fixed_expiry, test_weekend_moves_to_next_weekday_not_previous, inputs, test_valid_thread_bound_followup_and_mime_readback, test_followup_fail_closed, test_second_followup_requires_first_and_no_burst, test_explicit_acceptance_amendment_does_not_manufacture_delivery, test_acceptance_policy_preserves_every_stopping_condition, test_child_send_reuses_ledger_capacity_and_never_replays |
| `backend/tests/test_campaign_monitoring_contacts.py` | 339 | csv_bytes, mail, test_csv_validates_preserves_and_never_verifies, test_csv_wrong_schema_rejected, test_service_inboxes_never_selected, test_csv_type_does_not_authorize_contact, test_speculative_inquiry_requires_verified_facts_and_current_company_evidence, test_monitor_stops_followups_for_every_inbound, test_own_original_is_not_a_reply, test_monitor_only_get_known_thread_and_exact_reference, test_incomplete_or_wrong_thread_cannot_clear_followup, test_no_budget_no_request, test_send_endpoint_rejected, test_import_and_monitor_replay_preserves_optout, test_monitor_pipeline_cancels_and_deduplicates |
| `backend/tests/test_campaign_operational.py` | 165 | test_narrow_company_clearance, test_host_lock_cooldown_and_independent_channels, test_asset_loader_returns_verified_playwright_payload, test_contact_enrollment_preserves_window_and_is_idempotent |
| `backend/tests/test_campaign_outreach.py` | 190 | Campaign-derived permissions exercise the existing restricted Gmail HTTP transport. |
| `backend/tests/test_campaign_product_host.py` | 161 | test_existing_catalog_to_canonical_campaign_execution, test_network_policy_methods_destination_budget_and_pacing, test_trigger_credential_is_narrow_and_cannot_grant_campaign_authority, test_n8n_export_is_inactive_and_emergency_cli_defaults_to_no_connection |
| `backend/tests/test_campaign_renewal.py` | 71 | extend, test_renewal_preserves_accounting_start_and_replay, test_invalid_renewal_never_changes_policy, test_renewal_requires_stop_and_forbids_approval_reuse |
| `backend/tests/test_campaign_worker.py` | 152 | prepared, test_campaign_authorizes_normal_browser_submission_and_replay, test_unsupported_opportunity_does_not_stop_next_application, test_revoked_authority_blocks_effect_and_recovery_does_not_retry, test_stop_and_invalid_campaign_activation |
| `backend/tests/test_company_discovery.py` | 99 | job, report, test_automatic_projection_is_idempotent_without_company_fact_invention, test_manual_facts_survive_provider_only_record_and_company_case_variants, test_freehire_lead_not_presented_as_verified_employer_vacancy, test_sources_failures_and_nonrelevant_records_cannot_grow_registry, test_new_provider_evidence_preserves_all_company_records_and_first_observation |
| `backend/tests/test_controlled_discovery_verification.py` | 178 | budget, test_no_cross_budget_or_allowlist_expansion, test_get_intent_durable_and_replay_refused, test_conditional_pagination_and_request_budget, test_transport_non200_never_follows_redirect_or_reads_body, test_sensitive_or_unsupported_reference_suppressed, test_inventory_only_literal_references_no_computed_endpoints, test_api_denial_stops_without_substitution, test_api_timeout_retains_unknown_attempt_and_stops_batch, test_api_uses_adapter_normalization_without_extra_fetch, test_inventory_robots_disallow_stops_before_document, test_sizes_and_source_deadlines |
| `backend/tests/test_controlled_gmail_draft.py` | 375 | inputs, credentials, Server, test_exact_mime_roundtrip_and_attachment_binding, test_gmail_assigned_mime_id_requires_persisted_identity_and_exact_content, test_send_and_unbounded_operations_blocked_before_http, test_no_second_post_even_after_timeout, test_owner_and_one_draft_no_send_approval, test_expired_and_tampered_package_approval, test_isolation, test_token_refresh_account_and_scope_checks, test_create_replay_uses_same_ids_and_no_extra_events, test_uncertain_creation_reconciliation_never_posts_again, test_database_failure_after_post_recovers_via_exact_marker, test_content_conflict_and_owner_change_block_recreation, test_concurrent_workers_create_at_most_one_draft |
| `backend/tests/test_controlled_import.py` | 169 | staged, test_review_validates_without_activating_and_keeps_unknowns, test_review_cannot_become_a_live_permission, test_review_rejects_invalid_provenance_and_duplicate_campaign, command, test_import_gate_prevents_credential_access, test_import_saves_private_batch_only_and_preserves_prior_batch, test_failed_import_does_not_save_partial_batch |
| `backend/tests/test_controlled_outreach_executor.py` | 886 | Synthetic provider responses only; PostgreSQL tests use the disposable test database. |
| `backend/tests/test_conversation_context.py` | 212 | Conversational behaviour and privacy boundaries; no external actions or network. |
| `backend/tests/test_dashboard.py` | 159 | dashboard, login, test_dashboard_security_and_no_live_routes, test_dashboard_refuses_deployed_database, test_expired_session_can_reauthenticate_without_service_restart, test_dashboard_full_lifecycle_all_three_portals, test_dashboard_stop_and_limits, test_dashboard_mock_communications_deduplicate, test_dashboard_catalog_read_only_and_external_text_is_not_html |
| `backend/tests/test_discovery_cache.py` | 44 | test_unchanged_freshness_does_not_reconsume_evaluation_capacity, test_independent_sources_are_interleaved |
| `backend/tests/test_discovery_expansion.py` | 295 | source, payload, run, test_fixture_registry_never_network, test_live_sources_default_disabled, test_denied_ashby_sources_never_retried, test_lever_region_endpoints_and_normalization, test_ashby_publication_pay_and_untrusted_html, test_failure_classification_no_retry, test_bounded_pagination_complete_partial_and_duplicate, test_malformed_ashby_record_fails_closed, test_unlisted_closed_missing_pay_and_invalid_record_coverage, test_canonical_link_rejects_untrusted_targets, test_invalid_source_config, test_body_and_json_limits, test_network_failure_and_partial_snapshot_error, test_no_work_mode_or_date_inferred_from_location, test_ashby_onsite_and_compensation_text_fallback, test_source_request_rate_and_total_deadline |
| `backend/tests/test_discovery_expansion_postgres.py` | 111 | batch, test_metadata_persisted_and_authenticated_evidence_api, test_cross_source_review_never_merges_or_reserves, test_concurrent_new_provider_upsert_and_rollback, test_failed_snapshot_preserves_existing_jobs_and_evidence, test_legacy_greenhouse_lock_identity_preserved |
| `backend/tests/test_discovery_pilot.py` | 102 | fake, pilot, test_exact_manifest_and_single_use, test_unapproved_url_rejected_before_transport, test_no_replay, test_policy_denies_document, test_conditional_pagination, test_full_mock_batch_and_independence, test_intent_survives_timeout, test_batch_timeout, test_size_limit |
| `backend/tests/test_discovery_recovery.py` | 165 | test_allowlist_and_budgets_separate, test_pagination_condition_and_journal_replay, test_full_page_condition_and_delay, test_source_failure_does_not_prevent_other_provider, test_cli_independent_even_child_timeout, test_status_preserved_without_body_or_retry, test_status_partial_bytes_preserved_on_body_failure, test_manifest_integrity, test_captured_matching_keeps_missing_terms_unknown |
| `backend/tests/test_discovery_review.py` | 280 | sample, test_priority_boundaries, test_campaign_preference_does_not_invent_summer_intake, test_numeric_alignment_never_overrides_hard_failure, test_unknown_visa_dates_history_stay_unknown_and_legacy_gate_preserved, test_remote_exception_and_onsite_six_month_gate, test_evidence_and_human_review_cannot_be_forged_by_discovery, test_canonicalization_retains_requisition_and_track_identity, test_invalid_public_urls, test_preparation_keeps_personal_and_adaptable_answers_unfilled, test_package_hash_version_owner_resume_and_no_action_binding, test_review_db_isolation, test_concurrent_review_ingestion_and_replay, test_exact_proposed_limits_and_replay_with_synthetic_work |
| `backend/tests/test_draft_preparation.py` | 99 | proposal, test_unverified_contact_header_injection_and_authority_escalation_rejected, test_exact_package_hash_invalidated_by_material_changes, test_preparation_cannot_execute_any_external_action, test_missing_and_changed_attachment_blocks_use |
| `backend/tests/test_final_integration.py` | 322 | Connected synthetic workflow on disposable PostgreSQL; never real submissions. |
| `backend/tests/test_first_application_pilot.py` | 355 | Synthetic human relay against PostgreSQL; no claims of real Bear actions. |
| `backend/tests/test_form_compatibility.py` | 147 | field, test_typed_explicit_verified_mapping, test_bad_values_remain_manual, test_required_evidence_never_infers_server_validation, test_manual_controls_cannot_map, test_file_requirements_are_hints_and_not_upload_authority, test_ambiguous_identity_and_missing_mapping, test_malformed_url_fact_is_manual_instead_of_exception, test_local_browser_extraction_connected_to_compatibility_analysis, test_phase5d_synthetic_reconstructions_enter_manual_review |
| `backend/tests/test_general_controls.py` | 139 | Normal browser interactions in offline synthetic employer reconstructions only. |
| `backend/tests/test_gmail_compose_consent.py` | 141 | approval, setup, test_consent_does_not_authorize_writes, test_expired_authorization_stops_before_vault_or_browser, test_exact_compose_profile_get_and_separate_vault_readback, test_unexpected_credentials_rejected_before_profile_or_storage, test_wrong_account_not_stored, test_vault_readback_failure_is_not_success |
| `backend/tests/test_gmail_controlled_read.py` | 100 | approval, token, test_approval_must_be_explicit_exact_unique_and_bounded, test_only_profile_and_exact_message_gets_are_possible, test_expired_operation_has_no_network_access |
| `backend/tests/test_gmail_readonly_oauth.py` | 199 | approval, credentials, test_explicit_approval_schema, test_bad_approval_stops_before_credentials_or_browser, test_only_profile_get_is_used_and_account_must_match, test_profile_size_bound_and_safe_failure, test_scope_and_client_binding, setup, test_authorize_pkce_and_account_check_before_vault_write, test_load_refresh_is_bounded_isolated_and_fails_closed |
| `backend/tests/test_google_readonly.py` | 302 | resources, test_reads_only_three_allowlisted_docs_with_get, test_google_errors_stop_without_partial_results_or_raw_body, test_paths_ids_scopes_and_credential_ownership, test_plaintext_keyring_is_rejected, test_authorization_uses_pkce_loopback_and_os_vault, test_unknown_namespace_rejected_before_reading_credentials, test_load_uses_only_selected_vault_and_bounds_refresh, test_token_exchange_has_a_network_timeout, test_nested_tabs_and_tables_are_read_without_following_links, test_oversized_document_is_rejected, test_invalid_oauth_config_is_safe, test_revoked_consent_fails_closed_without_revealing_tokens, test_source_provenance_and_freshness, test_malformed_model_responses_are_safe |
| `backend/tests/test_greenhouse.py` | 126 | payload, test_normalization_preserves_unknowns_and_marks_fixture, test_missing_optional_fields_and_bad_record, test_invalid_payload, test_empty_board_is_valid, test_untrusted_html_is_text, test_fixture_never_uses_network, test_retries_safe_get_and_honors_retry_after, test_permanent_errors_not_retried, test_timeout_retry_bound, test_bad_json_and_long_backoff |
| `backend/tests/test_historical_review.py` | 225 | resource, test_all_classification_categories_use_synthetic_examples, test_html_is_text_only_and_attachments_and_remote_resources_not_used, test_subject_confirmation_not_misclassified_by_interview_footer, test_deadline_precision_timezone_and_injection_are_conservative, test_missing_role_and_deadline_stay_unknown, test_ambiguous_headers_rejected_without_private_error_text, test_review_rejects_nonisolated_database_before_any_statement, test_duplicate_and_notification_previews_are_atomic_and_private, test_concurrent_replay_creates_one_preview_and_one_message, test_review_rollback_and_isolation, test_association_requires_existing_manually_bound_thread_and_sender |
| `backend/tests/test_incremental_contacts.py` | 407 | contact, test_exact_professional_evidence_preserves_optout_and_original, test_missing_or_unsafe_evidence_is_held, test_nonofficial_destination_not_enrolled, test_reads_record_intent_before_network_and_never_retry, test_policy_canonicalization_and_document_slash_are_bounded, test_unsafe_policy_redirect_rejected, test_redirect_destination_requires_robots_permission, test_document_cross_host_redirect_rejects_unverified_policy_redirect, test_canonical_host_policy_precedes_document_and_follow_link, test_new_contact_is_deferred_without_spending_or_increasing_budget, test_batch_deferral_preserves_unattempted_contact_record, test_redirect_loop_stops_after_one_hop, test_careers_link_precedes_contact_footer_without_guessing, imported, test_legacy_redirect_recovery_is_not_starved_by_unseen_imports, test_recovery_preserves_cooldown_restrictions_and_company_bound, test_stale_bound_overlay_supplies_observed_source_without_mutating_import, test_stale_verified_lead_refresh_not_starved_and_recorded_domain_skipped, test_bad_or_future_timestamp_does_not_abort_or_clear_other_contacts, test_mailto_scheme_is_case_insensitive_but_exact_address_still_required |
| `backend/tests/test_independent_dashboard_ui.py` | 95 | Desktop/mobile local UI roundtrip; temporary loopback server, fictional data only. |
| `backend/tests/test_independent_executor.py` | 306 | Actual Playwright + PostgreSQL, synthetic Ethereal reconstruction only. |
| `backend/tests/test_investigation.py` | 72 | test_missing_employer_facts_have_inquiry_route_not_hard_failure, test_foreign_permission_never_inferred, test_current_hours_conflict_remains_ineligible_but_can_investigate_changed_terms, test_asset_and_history_independent_of_eligibility, test_india_investigation_precedes_higher_foreign_score, test_explicit_unpaid_cannot_become_inquiry_or_authority, test_unassessed_asset_is_not_reported_as_confirmed_missing |
| `backend/tests/test_local_chat_recovery.py` | 105 | Explicit new free-local chat attempts retain failed audit and never retry actions. |
| `backend/tests/test_local_qwen.py` | 158 | Local model boundary tests; synthetic transports, no model download or external calls. |
| `backend/tests/test_matching.py` | 155 | test_labeled_policy_cases, test_no_model_call_can_override_a_hard_failure, test_role_specific_unresolved_requirements_block_eligibility, test_model_output_validation_blocks_unsafe_advice, test_minimized_model_payload_omits_candidate_identity_and_provenance, test_valid_advisory_model_cannot_raise_deterministic_score, test_unknown_and_conflicted_facts_cannot_have_actionable_values, test_owner_mode_weights_and_timezone_constraints, test_evidence_must_match_listing, test_preview_is_authenticated_stateless_and_does_not_echo_invalid_pii, test_evaluation_reports_all_labels |
| `backend/tests/test_milestone2_public.py` | 67 | fake, test_exact_journal_no_replay, test_policy_denial_and_independent_groups, test_api_contract_dependency, test_redirect_and_timeout_consume_intent, test_structure_no_values_or_scripts |
| `backend/tests/test_operational_readiness.py` | 199 | Prepared production ledger and real-origin transport; all verification is offline/local. |
| `backend/tests/test_outreach.py` | 339 | test_outreach_transition_matrix, test_contact_rejects_private_guessed_unrelated_sources, test_contact_exact_public_email_and_exclusions, test_grounded_personalization, MaliciousModel, test_model_cannot_invent_outreach_claims, test_resume_provenance_stale_source_and_injected_company, message, test_labeled_classification_and_deadlines, test_response_schema_and_unsupported_extraction, test_timezones_preserved_and_relative_dates_not_guessed, test_mock_oauth_failures, test_sandbox_transport_account_scope_and_no_network, test_mime_attachment_and_changed_draft_blocked, test_policy_rejects_live_and_naive_windows, test_gmail_full_resource_parsing_and_original_timestamps, test_inactive_workflows_have_no_schedules_live_nodes_or_secrets, test_custom_template_and_uncertain_opportunity |
| `backend/tests/test_outreach_every_day.py` | 194 | Explicit daily authority, old-grant compatibility and shared prospective capacity. |
| `backend/tests/test_outreach_postgres.py` | 535 | db, Run, test_full_outreach_history_and_replay, test_duplicate_contact_company_owner_and_concurrent_discovery, test_idempotency_payload_conflict_and_stale_version, test_transaction_rollback_leaves_no_outbox_or_state, test_uncertain_send_is_never_retried_and_requires_positive_evidence, test_worker_crash_after_intent_is_blocked, test_default_draft_only_and_expired_campaign, test_explicit_other_owner_cannot_be_automatically_taken_over, test_approval_exact_hash_and_provider_draft_hash, test_daily_limit_counts_pending_uncertain_and_other_campaigns, test_concurrent_daily_limit_and_recipient_reservation, test_dispatch_rechecks_authorization, test_inbound_thread_sender_association_notifications_and_optout, test_unmatched_or_injected_email_does_not_change_state_or_alert, test_application_binding_does_not_bypass_submission_state, test_api_workflows_only_allow_drafts_and_mock_polling, test_cross_candidate_recipient_guard_and_bear_reservation, test_midnight_dispatch_does_not_bypass_new_day_limit, test_concurrent_dispatch_and_database_loss_after_provider_acceptance, test_urgent_assessment_and_notification_failure_never_auto_retries, test_malformed_provider_receipt_requires_verification, test_preparation_binds_candidate_and_company |
| `backend/tests/test_outreach_stages.py` | 218 | Ceilings increase only on audited health; consumption and unknowns survive. |
| `backend/tests/test_passive_dynamic.py` | 203 | Synthetic cache/transport only; no public fetches or employer scripts. |
| `backend/tests/test_portal_routing.py` | 84 | test_route_does_not_grant_authority, test_retained_portal_evidence_is_not_brand_compatibility, test_new_hard_requirement_overlay_preserves_original_catalog, test_unverified_portal_does_not_make_candidate_ineligible |
| `backend/tests/test_portfolio_release.py` | 99 | A public export must not copy operator files or silently ship broken documentation. |
| `backend/tests/test_postgres.py` | 127 | Real PostgreSQL tests; never replace these with SQLite as milestone evidence. |
| `backend/tests/test_product_completion.py` | 241 | Canonical assisted records and grounded model orchestration; no external transport. |
| `backend/tests/test_product_dashboard.py` | 157 | client, perform, test_save_dismiss_preparation_idempotency, test_local_planning_stop_and_no_live_actions, test_preferences_versioned_without_promoting_candidate_facts, test_developer_separation_and_real_only_read_model, workflow, test_complete_assisted_ui_api_flow_and_response_deduplication, test_campaign_stop_and_no_execution_capability, test_production_review_cannot_relabel_disposable_database |
| `backend/tests/test_readiness_dashboard.py` | 140 | Offline readiness presentation: never an approval engine or network client. |
| `backend/tests/test_server_vault_boundary.py` | 26 | test_partial_server_configuration_never_falls_back_to_another_vault, test_server_backend_is_explicit_and_uses_no_os_credentials |
| `backend/tests/test_sheets_live_sandbox.py` | 156 | Server, payload, test_scope_and_creation_do_not_require_account_wide_permissions, test_adapter_rejects_non_app_file_and_changed_marker, test_publish_is_raw_idempotent_and_reconciles_lost_ack, test_conflicts_and_sandbox_payload_isolation, test_event_replay_and_changed_command_detection |
| `backend/tests/test_standing_discovery.py` | 150 | No network: standing authorization budgets, access policy and provider independence. |
| `backend/tests/test_workflow.py` | 24 | test_workflow_is_inactive_and_calls_discovery_without_embedded_secrets, test_compose_exposes_only_loopback_and_requires_migration |
| `backend/tests/test_workspace_chat_actions.py` | 580 | Fictional data/transports only; real PostgreSQL locks and durable command records. |
| `backend/tests/test_workspace_live_catalog.py` | 141 | Live catalog refresh is a read-only projection, never a second discovery worker. |
| `scripts/audit_discovery_readiness.py` | 119 | Offline audit of retained listings; outputs candidate information only under private/. |
| `scripts/audit_portfolio.py` | 81 | Offline publication preflight. Reports locations, never credential or personal values. |
| `scripts/authorize_gmail_compose.py` | 38 | One explicit compose-consent/account checkpoint; never creates or sends Gmail content. |
| `scripts/authorize_gmail_readonly.py` | 42 | Stage 1 only. Requires explicit private scope/browser/profile approval; no inbox access. |
| `scripts/authorize_phase4_5.py` | 56 | Explicit Docs-only browser consent; never imports documents or reads the Phase 2 token. |
| `scripts/authorize_sheets_sandbox.py` | 32 | Run only after explicit drive.file consent approval; creates no files in Google. |
| `scripts/browser_worker.py` | 94 | One-shot local test worker. No production URL fallback, service, scheduler or migrations. |
| `scripts/build_mvp_catalog.py` | 414 | Offline ingestion and matching of approved captured public evidence. No HTTP surface. |
| `scripts/build_product_inputs.py` | 149 | Offline policy re-evaluation and bounded tracker projection. No external requests. |
| `scripts/build_release_candidate.py` | 205 | Build a private, hash-manifested portfolio archive. Never publishes or stages Git. |
| `scripts/campaign_control.py` | 42 | Local emergency stop. Default is a no-connection dry run; never resumes execution. |
| `scripts/check_approved_import.py` | 64 | Offline compatibility check of approved private inputs; no network or spreadsheet writes. |
| `scripts/controlled_outreach.py` | 202 | Attended outreach CLI. Default dry-run: no DB/vault/network. No automatic migrations. |
| `scripts/create_reviewed_gmail_draft.py` | 83 | One approved draft/replay; no sending, schedules, inbox scan or live tracker access. |
| `scripts/create_sheets_sandbox.py` | 49 | Create exactly one approved integration spreadsheet; no retries on ambiguous creation. |
| `scripts/download_embedding_model.py` | 91 | Explicit download of a pinned public ONNX graph; never called during inference. |
| `scripts/evaluate_intelligence.py` | 116 | Actual local embedding benchmark; remote LLM rows remain explicitly pending. |
| `scripts/evaluate_phase2.py` | 15 | Evaluate the checked-in synthetic matching cases without network or credentials. |
| `scripts/export_product_readiness.py` | 52 | Export private local preparation records and non-personal verification metadata. |
| `scripts/first_application_pilot.py` | 63 | Local journal CLI, not an application submitter. No Google or browser operations. |
| `scripts/import_phase4_5.py` | 59 | One bounded, explicitly authorized Docs read; private staging only, no live activation. |
| `scripts/init_env.py` | 23 | Generate local secrets without printing them or overwriting existing settings. |
| `scripts/inspect_passive_dynamic.py` | 72 | One explicitly approved passive batch. Default is dry-run with zero network calls. |
| `scripts/inspect_phase5d.py` | 94 | Default offline preflight; explicit flag consumes the single approved inspection batch. |
| `scripts/local_mvp.py` | 235 | Start a separate loopback-only MVP against a dedicated disposable database. |
| `scripts/phase2.py` | 132 | Read-only OAuth, document snapshots and local matching; never sends or submits. |
| `scripts/phase3.py` | 187 | Local sandbox verification/demo; no Google credentials, personal documents or live actions. |
| `scripts/phase4.py` | 189 | Reproduce Phase 4 synthetic evaluation, sandbox demo or full regressions. |
| `scripts/phase5.py` | 48 | Reproduce a synthetic browser preview. No real URLs, credentials, database or submit option. |
| `scripts/preflight_phase4_5.py` | 197 | Read-only local infrastructure audit. Never starts services or loads Google credentials. |
| `scripts/prepare_application_ledger.py` | 12 | Generate an inert SQL review bundle. This command cannot provision or migrate a database. |
| `scripts/read_gmail_test_messages.py` | 51 | Read one explicitly approved exact-ID historical batch; no search or Gmail writes. |
| `scripts/refresh_milestone2_evidence.py` | 144 | Bind captured static form evidence to private planning inputs, without browser actions. |
| `scripts/refresh_product_discovery.py` | 60 | One standing-authorized public discovery refresh; no uploads or execution transports. |
| `scripts/reproject_product_discovery.py` | 86 | Reprocess retained public responses offline; never repeats an HTTP request. |
| `scripts/research_workspace.py` | 110 | Private local document workspace; read-only production feeds, no campaign executor. |
| `scripts/run_discovery_pilot.py` | 70 | Approved pilot runner. One owned process, one immutable budget, no retries. |
| `scripts/sync_sheets_sandbox.py` | 49 | One explicit synchronization pass for the approved synthetic Sheet trial; no schedule. |
| `scripts/test_selected.py` | 16 | Run selected tests using only the existing disposable test database. |
| `scripts/verify_approved_discovery.py` | 89 | Default dry-run. Two separately approved one-use read batches; no browser startup. |
| `scripts/verify_complete_ui.py` | 132 | Authenticated local UI checks with privacy-safe response projections for screenshots. |
| `scripts/verify_discovery_recovery.py` | 79 | Independent owned provider runs. Default dry-run never requests a source. |
| `scripts/verify_historical_gmail.py` | 160 | Offline Stage 2 analysis/persistence/replay; never loads OAuth or calls Gmail. |
| `scripts/verify_milestone2_public.py` | 70 | Execute only the approved 17-GET manifest once, under an owned 600-second watchdog. |
| `scripts/verify_mvp_ui.py` | 92 | Exercise only the loopback local MVP UI. No external URL or real candidate form action. |
| `scripts/verify_phase4_n8n.py` | 229 | Run inactive Phase 4 workflows using a NEW temporary API container. |
| `scripts/verify_product_migration.py` | 73 | Rehearse 0004/0005 only in a freshly created disposable database; refuse reuse. |
| `scripts/verify_product_ui.py` | 162 | Real loopback UI verification; sanitized screenshots, no external requests. |
| `scripts/verify_readiness_ui.py` | 128 | Offline UI verification with retained public catalog and private package metadata. |
| `scripts/verify_real_discovery.py` | 325 | Offline real-listing verification in a dedicated local PostgreSQL review database. |
| `scripts/verify_recovery_offline.py` | 277 | Offline retained-payload ingestion and private matching; disposable transaction only. |
| `scripts/verify_server_vault.py` | 51 | Offline synthetic Linux credential-store checks; never reads or exports real credentials. |
| `scripts/verify_sheets_sandbox.py` | 262 | Explicit synthetic PostgreSQL/real-Sheets trial; never calls Bear or an employer. |

### Non-Python baseline assets

- `.dockerignore`
- `.env.example`
- `.gitattributes`
- `.gitignore`
- `AGENTS.md`
- `ARCHITECTURE.md`
- `Dockerfile`
- `Dockerfile.hosted`
- `Dockerfile.product`
- `PROGRESS.md`
- `PROJECT_SPEC.md`
- `README.md`
- `RELEASE_MANIFEST.json`
- `ROADMAP.md`
- `alembic.ini`
- `backend/app/dashboard/static/app.js`
- `backend/app/dashboard/static/assistant.css`
- `backend/app/dashboard/static/assistant.js`
- `backend/app/dashboard/static/developer.html`
- `backend/app/dashboard/static/independent.js`
- `backend/app/dashboard/static/index.html`
- `backend/app/dashboard/static/portal-routes.json`
- `backend/app/dashboard/static/product.css`
- `backend/app/dashboard/static/product.html`
- `backend/app/dashboard/static/product.js`
- `backend/app/dashboard/static/readiness.js`
- `backend/app/dashboard/static/style.css`
- `backend/app/dashboard/static/workflows.js`
- `backend/app/dashboard/static/workspace-theme.css`
- `backend/app/dashboard/static/workspace-ui.css`
- `backend/app/dashboard/static/workspace-ui.js`
- `backend/app/dashboard/static/workspace.html`
- `backend/app/dashboard/static/workspace.js`
- `backend/fixtures/ashby.json`
- `backend/fixtures/greenhouse.json`
- `backend/fixtures/lever.json`
- `backend/fixtures/phase5d_static_structures.json`
- `backend/migrations/script.py.mako`
- `backend/tests/workspace_language.cjs`
- `browser_alembic.ini`
- `config/alternative_portal_verification.json`
- `config/application_execution_prepared.json`
- `config/application_ledger/01_provision.sql`
- `config/application_ledger/02_canonical_0004.sql`
- `config/application_ledger/03_app_exec_0001.sql`
- `config/application_ledger/04_restricted_access.sql`
- `config/application_ledger/contact_read_grant.sql`
- `config/application_ledger/manifest.json`
- `config/application_ledger/product_0005_grants.sql`
- `config/campaign_source_registry.json`
- `config/careerpilot_campaign_limits.json`
- `config/deployment_readonly.yml`
- `config/deployment_restore_rehearsal.yml`
- `config/deployment_rollback.yml`
- `config/deployment_rollback_recovery.yml`
- `config/discovery_recovery_proposal.json`
- `config/discovery_smoke_proposal.json`
- `config/discovery_verification_sources.json`
- `config/dynamic_inventory_proposal.json`
- `config/ethereal_runtime_proposal.json`
- `config/gmail_draft_scope_plan.json`
- `config/hosted.compose.yml`
- `config/intelligence.example.json`
- `config/milestone2_verification_proposal.json`
- `config/multi_company_discovery_pilot_proposal.json`
- `config/mvp_captured_role_facts.json`
- `config/passive_dynamic_inspection_proposal.json`
- `config/phase4_5_google_plan.json`
- `config/phase5d_inspection_allowlist.json`
- `config/product_discovery_sources.json`
- `config/product_review.compose.yml`
- `config/publication_allowlist.json`
- `config/sources.json`
- `config/sources_expansion.example.json`
- `docker-compose.yml`
- `docs/AI_EVALUATION.md`
- `docs/DEMO.md`
- `docs/INTERVIEW_GUIDE.md`
- `docs/PRE_V2_CHECKPOINT.md`
- `docs/SECURITY.md`
- `docs/SETUP.md`
- `docs/intelligence_evaluation.json`
- `docs/releases/public-baseline-2508a2d5.manifest.json`
- `evaluation/intelligence_cases.json`
- `evaluation/phase2_cases.json`
- `evaluation/phase4_responses.json`
- `outreach_alembic.ini`
- `pilot_alembic.ini`
- `pyproject.toml`
- `requirements-intelligence.lock`
- `requirements.lock`
- `scripts/open_research_workspace.ps1`
- `scripts/start_local_qwen.ps1`
- `uv.lock`
- `workflows/n8n/campaign.json`
- `workflows/n8n/discovery.json`
- `workflows/n8n/outreach_sandbox.json`
- `workflows/n8n/responses_sandbox.json`

## Phase 2 local extension

The dashboard composes app.profiles only when explicitly enabled on simulation.
The existing product and assistant hosts expose the same My profile link and
authenticated /api/v2/setup document. Browser assets use the current static mount,
native form controls, same-origin fetch and no external dependencies.
[Profile architecture](PROFILE_ARCHITECTURE.md) describes the Core repository,
revision lifecycle, optional schema and read-only adapters. [Onboarding](ONBOARDING.md)
covers the dedicated synthetic launcher.

Product formatting now runs outside the locked read transaction. Route evidence
is indexed once per synchronous projection. Phase 2 personal search filters the
current catalogue before the existing ranking and pagination service. The local
assistant's unscoped opportunity branch uses the same mandatory preferences.
The company registry supplies observations. The matching engine and preparation
preview read the evidence without changing package history. The assistant
document registry participates in the same transaction as new résumé references.

## Phase 3A Aurora

The isolated [Vue client](FRONTEND_ARCHITECTURE.md) builds to frontend/dist.
The profiles demo accepts --aurora for an optional /v2/ mount on loopback
port 8017. The default-off switch requires a simulation host. FastAPI checks
the existing session for the HTML and static assets. Hash navigation keeps
legacy URLs and /api/v2/setup distinct. A standalone Vite preview on port
4173 serves only compiled demonstration assets. Neither mode reads profile
records, calls a provider or offers execution commands. The existing Python,
worker, PostgreSQL, n8n and hosted launch paths keep their dependencies.

## Phase 3B connected Aurora

A separate --aurora-connected option on the local profile host mounts the
same compiled client with [authenticated projected reads and bookmarks](API_CONTRACTS.md).
The optional local MVP host also requires --profiles. The default mount stays
off. Simulation only, one operator, no schema change. Production review and
campaign hosts reject the mount. See the [report and rollback](PHASE_3B_REPORT.md).
