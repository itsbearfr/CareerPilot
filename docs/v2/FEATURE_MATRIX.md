# Feature preservation matrix

Phase 1 adds F69 below; all 68 historical capability groups and their live-readiness limits
remain. Opportunity ownership moves from dashboard product/discovery and assistant intents
to `app.opportunities`; `assistant.catalog` and dashboard helpers remain compatibility paths.
Planning persistence moves unchanged to `repositories.planning`. No execution feature is
removed, newly authorized or relabeled as live-verified.

| ID / feature and purpose | Source owner | API / entrypoint | DB / external dependencies | Status / evidence tests | Limitation / compatibility requirement | V2 phase |
| --- | --- | --- | --- | --- | --- | --- |
| F69 Shared opportunity identity/projection/query | `opportunities/`, `repositories/planning.py`; legacy adapters | `/api/product/opportunities/query`, Python service | existing J/P; no new provider | local parity/API/browser verification recorded in Phase 1 report | preserve caller modes, old IDs/hashes, stable order and no action authority | 1 |

Baseline `d1ea084b6347c0fa12b77b518a29bb863c726258`; source-traced and tested locally.
The 68 capabilities below cover existing runtime areas and explicitly identify missing
roadmap capabilities. A passing synthetic test is not a live-provider outcome.

Status legend (applies to the stated scope of each row): **V** = Implemented and verified;
**U** = Implemented but unverified; **S** = Synthetic or sandbox only;
**R** = Requires private configuration; **D** = Intentionally disabled;
**P** = Partially implemented; **M** = Missing.
Verification means the regression behavior described here, not exhaustive coverage or
production activation. Exact suite results and limitations are in
[REGRESSION_BASELINE.md](REGRESSION_BASELINE.md).

Paths under `app/` are relative to `backend/`; test names are relative to `backend/tests/`
and omit `.py`. DB abbreviations: **J** jobs/discovery_runs, **A** applications/attempts/history,
**B** campaign_budgets/bindings/reservations, **Q** queue_inbox/outbox,
**C** contacts/outreach/campaigns/communications, **P** dashboard_local.planning_state,
**I** inference_records, **E** outreach_execution, **X** application_execution,
**L** browser_local, **H** pilot. These are mapped in [database architecture](DATABASE_ARCHITECTURE.md).

## Discovery, matching and preparation

| ID / feature and purpose | Source owner | API / entrypoint | DB / external dependencies | Status / evidence tests | Limitation / compatibility requirement | V2 phase |
| --- | --- | --- | --- | --- | --- | --- |
| F01 Configured discovery API: bounded source ingestion | `app/main.py`, `services/discovery.py` | POST `/discovery`, GET `/sources`, `/jobs`, `/discovery/runs/{id}/evidence` | J; HTTP via registry | V; `test_api`, `test_postgres` | source IDs, auth, pagination, sanitized failures, fixture segregation | 1,4 |
| F02 Greenhouse normalization | `adapters/greenhouse.py` | configured discovery | J; fixed public ATS host | V for fixtures/mocked HTTP; `test_greenhouse` | source permission/live state not revalidated here; retain IDs and text normalization | 4 |
| F03 Lever/Ashby bounded boards | `adapters/public_boards.py`, `lever.py`, `ashby.py` | configured discovery | J; provider public endpoints | V for local transports; `test_discovery_expansion` | pagination/request/time/byte bounds; Lever EU identity prefix | 4 |
| F04 FreeHire and GitHub tracker discovery | `adapters/aggregators.py`, `standing.py` | source config / refresh | J,P; approved public aggregators | V for mocks; `test_discovery_expansion`, `test_standing_discovery` | aggregator provenance is not original-employer or submission evidence | 4 |
| F05 Upsert, freshness and duplicate proposals | `repositories/jobs.py`, `adapters/duplicates.py` | `/jobs`, discovery evidence | J; PostgreSQL locks/unique indexes | V; `test_postgres`, `test_discovery_expansion_postgres` | preserve first_seen; no closure inference on failure; no fuzzy auto-merge | 1,4 |
| F06 One-use public inspection/recovery batches | `adapters/pilot.py`, `milestone2.py`, `recovery.py`, `controlled_verification.py` | corresponding `run/verify/refresh` scripts | private journals; explicitly approved HTTP reads | R; mock tests `test_discovery_pilot`, `test_milestone2_public`, `test_controlled_discovery_verification`, `test_discovery_recovery` | historical proposals are not fresh authorization; no batch rerun without authority | 4 |
| F07 Standing discovery projection/cache | `dashboard/discovery.py`, `adapters/standing.py` | POST `/api/product/discover` | J,P,B; approved public GETs | V for injected transports; `test_standing_discovery`, `test_discovery_cache` | interleave sources; exclude observation time from evaluation hash; no extra read charges | 1,4 |
| F08 Strict factual matching | `matching/engine.py`, `schemas.py`, `inputs.py` | `/matching/preview`, `scripts/phase2.py` | stateless; approved source snapshots | V; `test_matching`, `test_v2_baseline` | reviewed evidence required; unknown is distinct from conflict; 30/25/20/15/10 rubric | 1,5 |
| F09 Investigation and review ranking | `matching/investigation.py`, `discovery_review.py` | offline review / product projection | P; verified local profile | V; `test_investigation`, `test_discovery_review` | alignment score differs from strict matching; preserve track/date provenance | 1,5 |
| F10 Application eligibility policy | `matching/application_policy.py` | product jobs / campaign adapter | P; none | V; `test_application_policy_v2`, `test_v2_baseline` | potentially_eligible is not submission_authorized; hard conflicts override scores | 1,5 |
| F11 Private imported facts and approval overlays | `integrations/google_readonly.py`, `approved_import.py`, `controlled_import.py` | import/check scripts | private snapshots/vault; Google OAuth | R; `test_google_readonly`, `test_approved_import`, `test_controlled_import` | exact evidence hashes, no implicit external authority | 2,8 |
| F12 Package/answer/résumé preparation | `applications/preparation.py`, `fixtures.py` | `/sandbox/applications/{id}/commands` prepare | A,B; local verified assets | S; `test_application_domain`, `test_application_postgres` | exact hashes and personal confirmations; same approved attachment bytes | 2,8 |
| F13 Assisted real-role review records | `applications/assisted.py`, `dashboard/product.py` | `/api/product/actions`, POST `/api/workflows` | A,P,B; no transport | V; `test_product_completion`, `test_product_dashboard` | opening a link/enquiry does not mark submitted; keep evidence class | 3,8 |

## Workspace, documents and intelligence

| ID / feature and purpose | Source owner | API / entrypoint | DB / external dependencies | Status / evidence tests | Limitation / compatibility requirement | V2 phase |
| --- | --- | --- | --- | --- | --- | --- |
| F14 Product planning UI, saved/dismissed jobs | `dashboard/product.py`, static `product.*` | `/`, `/api/product`, `/api/product/actions` | P; browser | V; `test_product_dashboard`, `test_readiness_dashboard` | broad JSON response, legacy keys and expected_version retained | 1,3 |
| F15 Conversational workspace UI | static `workspace.html`, `workspace-ui.js`, styles | `/` with assistant config | P; browser | V for existing test scopes; `workspace_language.cjs`, `test_assistant_workspace` | bounded language/browser checks are not full accessibility coverage | 3,6 |
| F16 Legacy/developer interfaces | static `developer.html`, `index.html`, `app.js`, `workspace.js` | `/developer`, `/static/*`, legacy routes | A,B,C,Q,L | S; `test_dashboard`, Node rendering | preserve route/selector compatibility; production synthetic routes restricted | 3 |
| F17 Read-only live catalogue projection | `assistant/catalog.py` | assistant/product refresh callbacks | J,P; local overlay | V; `test_workspace_live_catalog` | 30-second TTL; 3,000-row cap; exact URL collapse; cache provenance | 1,4 |
| F18 Conversation isolation and context | `assistant/conversation.py`, `service.py` | `/api/product/assistant/chat` | P; none | V; `test_conversation_context`, `test_workspace_chat_actions` | conversation IDs, known URL/company/ordinal resolution, ambiguity clarification | 1,6 |
| F19 Deterministic search, help, status and CV-fit answers | `assistant/intents.py`, `retrieval.py`, `operations.py` | chat and `/operations` | P,A,C,B,E; read-only sessions | V; `test_workspace_chat_actions`, `test_v2_baseline` | current lexical/filter semantics; no arbitrary tools; no model permission | 1,6 |
| F20 Typed hosted chat consent | `conversation.typed_payload`, `intelligence/runtime.py`, `hosted.py` | chat | P,I; separately configured Groq | R; mock/sentinel tests `test_workspace_chat_actions` | default off; four shared turns; stored private evidence excluded | 6 |
| F21 Public job explanations | `conversation.public_payload`, `intelligence/hosted.py` | chat with selected job | I; separately configured Groq | R; `test_conversation_context`, `test_workspace_chat_actions` | derived public questions only; never raw private prompts/CVs/emails | 6 |
| F22 Local Qwen/Ollama chat and tailoring | `intelligence/local.py`, `local_tailoring.py` | existing model config / launcher | I; local model service/assets | R; `test_local_qwen`, `test_local_chat_recovery` | no assets distributed; bounded retries only for finished free local chat failures | 6,8 |
| F23 Paid structured OpenAI adapter | `matching/providers.py`, `intelligence/runtime.py` | internal configured provider | I; paid API credential/budget | D by default; fake providers in `test_matching`, `test_product_completion` | no paid invocation in baseline; explicit spending/private-data gates | 6,12 |
| F24 Model cache, cost reservations, fallback and grounded outputs | `intelligence/runtime.py`, `tasks.py` | workflow extraction/writing/chat | I; injected provider | V; `test_product_completion`, `test_local_chat_recovery` | unknown-cost hold, exact fact IDs/quotes, model/prompt versions; no quality claim | 6,12 |
| F25 Local MiniLM embeddings and evaluation | `intelligence/semantic.py`, `scripts/evaluate_intelligence.py` | internal advisory ranking | private pinned ONNX assets | R; retained historical evaluation | weights absent here; default blend zero; historical metrics are not rerun results | 5,12 |
| F26 Bounded PDF/DOCX import | `assistant/documents.py`, `document_worker.py` | `/api/product/assistant/upload` | P; private files; pypdf/docx child | V; `test_assistant_workspace` | 8 MiB default, 16 MiB max config, 30 PDF pages, 20s child; no OCR | 2,8 |
| F27 Approved base CV, comparison and versioned exports | `assistant/service.py`, `documents.py` | `/api/product/assistant/base`, `/generate`, `/download/{key}/{kind}` (same assistant prefix) | P; private PDF/DOCX | V; `test_assistant_workspace` | fact preserving drafts; approval does not replace campaign asset; no LaTeX export | 8 |
| F28 Local pasted job/research source library | `assistant/api.py`, `service.py` | `/assistant/jd`, `/upload` | P/private files | V; `test_assistant_workspace` | user text remains untrusted, not permission/evidence of truth | 4,6,8 |
| F29 Local activity, deadlines and reminders | `assistant/notifications.py`, `dashboard/communication.py` | `/assistant/alerts`, workflow message review | C,P | V; `test_assistant_workspace`, `test_product_completion` | ambiguity preserved; no real calendar event creation | 11 |
| F30 Configurable arbitrary profile onboarding | current product preferences and import only | existing preference actions | P/private facts | P; `test_product_dashboard` | no general V2 onboarding/relational profile versions; preferences not verified facts | 2 |

## Application, browser and queue controls

| ID / feature and purpose | Source owner | API / entrypoint | DB / external dependencies | Status / evidence tests | Limitation / compatibility requirement | V2 phase |
| --- | --- | --- | --- | --- | --- | --- |
| F31 Canonical application lifecycle | `applications/domain.py`, `service.py`, `api.py` | `/sandbox/applications*` and `/api/sandbox/*` | A,Q,B | S for direct router; `test_application_domain`, `test_application_postgres` | owner, version, event replay, protected transitions and exact receipts | 3 |
| F32 Aggregate budgets and reservations | `applications/budgets.py`, `planning_budget.py`, `production.py` | `/integration-sandbox/budgets*`, internal services | B | V; `test_campaign_budgets`, `test_campaign_renewal` | ceilings not quotas; pending/uncertain retain capacity; IST date accounting | all |
| F33 Sheets queue/outbox synchronization | `applications/sync.py`, `integrations/sheets_sandbox.py` | `/sandbox/queue/*` | Q,A; mock Sheets | S; `test_application_postgres`, `test_final_integration` | event/version/hash conflict reporting; idempotent publication | 9 |
| F34 Restricted real Sheets sandbox transport | `integrations/sheets_live_sandbox.py`, `sheets_oauth.py` | creation/sync scripts | private per-file OAuth; Google Sheets | R; `test_sheets_live_sandbox` | app-created synthetic sheet only, marker/identity checks | 9 |
| F35 Browser field inspection and mapping | `browser/compatibility.py`, `general.py`, `inspection.py` | inspection scripts / package preview | local fixtures or approved public reads | V for mocks; `test_form_compatibility`, `test_browser_inspection`, `test_general_controls` | no CAPTCHA/auth/assessment bypass or guessed declarations | 3,4 |
| F36 Closed local previews and synthetic uploads | `browser/local.py`, `fixtures.py` | `/api/preview/{id}/{portal}` | L,A,B; Chromium | S; `test_browser_local`, `test_browser_worker` | fixed local intercepted portals and synthetic bytes only | 3,14 |
| F37 Browser worker claims, leases and watchdog | `browser/worker.py`, `supervised.py` | worker CLI; `/api/worker/*` | Q,A,B,L; Windows owned child/Chromium | S; `test_browser_worker`, `test_browser_submission` | one-shot execution; fencing/STOP/lease and crash recovery must remain | 9 |
| F38 Synthetic submit/receipt/reconciliation | `browser/submission.py`, `mock_portal.py`, `mock_store.py` | `/api/approve/{id}`, worker/publish/reconcile | A,Q,B,L | S; `test_browser_submission` | actual local form post, synthetic receipt; unknown never replayed | 3,9,14 |
| F39 Controlled campaign browser transport | `browser/campaign.py`, `ethereal.py`, `readonly.py` | campaign worker/private operator tools | A,X,B; private assets; browser | D live path; `test_campaign_execution` exercises mocks | no real portal success claimed; exact destination/adapter/consent required | 9,14 |
| F40 Independent attended local executor UI | `browser/independent.py`, `dashboard/independent.py` | `/api/independent/*` | A,L,P,B | S; `test_independent_executor`, `test_independent_dashboard_ui` | desktop/mobile test requires ignored parent directory; real execution disabled | 3,14 |
| F41 Human relay pilot and result import | `pilot/handoff.py`, `models.py` | `scripts/first_application_pilot.py` | H; human reviewed relay | S; `test_first_application_pilot` | one durable case; attestations not authentication; no journal downgrade | 3,14 |
| F42 Portal routing and passive inspection | `browser/routing.py`, `passive.py`, static `portal-routes.json` | product routing / inspection scripts | P/private captured evidence | V for fixture controls; `test_portal_routing`, `test_passive_dynamic` | historical routes need separate revalidation; hold uncertainty/manual handoff | 4 |

## Campaigns, contacts and correspondence

| ID / feature and purpose | Source owner | API / entrypoint | DB / external dependencies | Status / evidence tests | Limitation / compatibility requirement | V2 phase |
| --- | --- | --- | --- | --- | --- | --- |
| F43 Campaign grants, revocation and scope | `campaigns/authorization.py`, `store.py` | workflow actions / `campaign_control.py` | B,X | V; `test_campaign_authorization`, `test_campaign_activation` | immutable hash-bound grants; expected versions, limits, expiry and STOP | all |
| F44 Controlled hourly progression | `campaigns/cycle.py`, `product_host.py`, `operational.py` | `/api/workflows/autonomous-cycle` | P,J,A,B,Q,X,E; private host services | R; `test_campaign_cycle`, `test_campaign_product_host`, `test_campaign_operational` | shared lock/cooldown; both tracks; per-channel holds; no schedule activated | 9,10 |
| F45 Company registry without invented vacancies | `campaigns/company_discovery.py` | internal discovery projection | P; captured public evidence | V; `test_company_discovery` | company prospects can exist without a job; not full independent company model | 4,7 |
| F46 Contact import and employer-owned discovery | `campaigns/prospects.py`, `contact_discovery.py` | private importer / internal refresh | C,P; official evidence | V for mocks; `test_campaign_contact_discovery`, `test_campaign_monitoring_contacts` | no guessed addresses or imported-address authority | 7 |
| F47 Incremental contact verification | `contact_verification.py`, `contact_http.py` | scheduled/explicit prepare | C,P,E; pinned GETs/robots | V for mocks; `test_incremental_contacts`, `test_workspace_chat_actions` | shared durable window, freshness, per-host budgets, exclusions survive refresh | 7 |
| F48 Contact clearance and suppression | `contact_clearance.py`, `outreach/execution_ledger.py` | internal pre-send | C,E; permitted read transport | V for mocks; `test_campaign_monitoring_contacts`, `test_controlled_outreach_executor` | company duplicates, opt-outs, stale monitoring and unknown operations hold | 7 |
| F49 Sandbox enquiry generation and drafts | `outreach/domain.py`, `generation.py`, `service.py`, `api.py` | `/communications/sandbox/*` | C; mock Gmail and factual provider | S; `test_outreach`, `test_outreach_postgres` | verified fact/template composition; no router live-send endpoint | 7 |
| F50 Offline exact draft proposals | `outreach/draft_preparation.py` | local proposal scripts | private files; none | V; `test_draft_preparation` | file review/attachment hash, no network surface | 7 |
| F51 Single controlled real Gmail draft | `outreach/controlled_draft.py`, `integrations/gmail_draft_only.py` | `create_reviewed_gmail_draft.py` | C; private OAuth | R; `test_controlled_gmail_draft` | one exact approved draft; uncertain write never auto-replayed | 7 |
| F52 Controlled Gmail send and readback | `outreach/execution_domain.py`, `execution_ledger.py`, `integrations/gmail_controlled_send.py` | guarded operator/campaign dispatch | E; private Gmail OAuth/assets | R; `test_controlled_outreach_executor`, `test_campaign_attachments` | acceptance is not delivery; exact MIME/recipient/account/attachment; no resend uncertainty | 7 |
| F53 Explicit chat outreach bridge | `assistant/outreach_bridge.py`, `campaigns/chat_outreach.py` | `/api/workflows/outreach-preview`, `/prepare`, `/request` | P,B,E; scoped loopback bridge | R; `test_workspace_chat_actions` | 1–20 requested, bounded remaining capacity; preview never verifies/sends; shared lock | 6,7 |
| F54 Gmail OAuth/read scopes and vault | `integrations/gmail_*consent.py`, `gmail_readonly_oauth.py`, `gmail_controlled_read.py`, `server_vault.py` | explicit authorization/read scripts | private credential manager or server vault | R; `test_gmail_compose_consent`, `test_gmail_readonly_oauth`, `test_gmail_controlled_read`, `test_server_vault_boundary` | account/scope grants separate from action authority; no fallback vault on partial setup | 7,14 |
| F55 Thread monitoring and classification | `campaigns/monitoring.py`, `outreach/responses.py` | internal bounded monitor / sandbox monitor | C,E,P,A; Gmail exact bound threads | V for mocks; `test_campaign_monitoring_contacts`, `test_outreach_postgres` | not whole mailbox; stale/partial coverage blocks follow-ups; deduplicate account/message | 7,11 |
| F56 Historical email review | `outreach/historical_review.py` | explicitly authorized private review script | private report/evidence; Gmail readonly | R; `test_historical_review` | historical results and previews are not fresh dispatch authority | 7,11 |
| F57 Day 4/Day 9 follow-ups | `campaigns/followups.py` | internal host follow-up cycle | E,B,P; existing sender/monitor | V for mocks; `test_campaign_followups`, `test_outreach_every_day` | max two; thread and 09–18 IST; one/cycle; weekday/all-days policy preserved | 7 |
| F58 Staged ceilings and operating-day amendments | `campaigns/outreach_stages.py`, `authorization.py` | authorized operator command | B,E,P | V; `test_outreach_stages`, `test_outreach_every_day`, `test_campaign_renewal` | no STOP release, limit/expiry reset or retroactive authority | 7 |
| F59 Sandbox notifications and summaries | `outreach/notifications.py` | sandbox monitor/summary | C; mock notification/Telegram protocol | S; `test_outreach`, `test_outreach_postgres` | no real notification delivery enabled; outbox deduplication | 11 |

## Infrastructure and future gaps

| ID / feature and purpose | Source owner | API / entrypoint | DB / external dependencies | Status / evidence tests | Limitation / compatibility requirement | V2 phase |
| --- | --- | --- | --- | --- | --- | --- |
| F60 Authenticated local product boundary | `dashboard/api.py`, `main.py` | login, host modes, all routes | private bootstrap/cookie or API key | V; `test_dashboard`, `test_workspace_chat_actions`, `test_api` | strict loopback/Origin/size/CSP/session and scoped machine paths | all |
| F61 Independent migration histories and prepared roles | four Alembic trees; `config/application_ledger/` | migration CLI / preparation scripts | PostgreSQL | V on disposable schemas; `test_postgres`, `test_campaign_execution`, `test_operational_readiness`, `test_v2_baseline` | no persistent migration authority; exact historical bundle hashes retained | 2,14 |
| F62 n8n workflow contracts | `workflows/n8n/*.json` | manual/schedule to existing authenticated endpoints | n8n/HTTP credential references | D exports inactive; `test_workflow`, `test_campaign_activation`, `test_final_integration` | hourly/daily payloads preserved; no embedded secrets; import not authority | 10 |
| F63 Docker/hosted review/recovery candidates | Dockerfiles, `config/*compose.yml`, deployment YAML | operator deployment/rehearsal tools | Docker/PG/n8n/private mounts | U as fresh deployment; configuration tests only | no image build/cutover, restore or service restart executed | 14 |
| F64 Release sanitization and reproducible local checks | `build_release_candidate.py`, `audit_portfolio.py`, `v2_baseline.py` | audit-only / local test runner | Git, allowlist, lockfiles | V for audit/tests; `test_portfolio_release` | no automatic publication, private files or screenshots; preserve old manifest | 0,12,14 |
| F65 General background task queue | existing one-shot outbox workers only | no Celery/Redis endpoints | none installed | M for general queue | retain existing leases/outbox before adding broker | 9 |
| F66 V2 UI and typed natural-language automation builder | legacy UI/n8n only | no `/api/v2` or Next.js app | none | M | additive opt-in UI and rule revision/run identity required | 3,10 |
| F67 Calendar/ICS, interview packs, broader analytics | basic deadline/summary features F29/F59 | no calendar write/export endpoints | none configured | P | no full calendar integration or analytics event model | 11 |
| F68 Multi-user ownership, browser extension, referral management | no current implementation | none | none | M | single operator state; do not claim SaaS isolation | 13A–C |

## Coverage and live-readiness interpretation

Tests use fake HTTP/providers, `.invalid` destinations, synthetic identities and local
mock portals. Native database and Chromium execution is real; its contents/outcomes are
synthetic. Existing operator evidence described in the README was not inspected, rerun
or imported. Real Gmail, live crawlers, paid inference, production schemas and schedules
remain outside this baseline. A private-configuration requirement does not mean the
source is missing; a tested adapter does not mean its current external service is ready.

## Phase 2 local additions

| Capability | Implementation | Verification boundary |
| --- | --- | --- |
| Profiles and evidence | Versioned claims, replace/reject/confirm, comparison and restore | Synthetic PostgreSQL and typed API |
| Availability | Multiple independently confirmed intervals and legacy identifiers | No campaign creation |
| Preferences | Versioned hard filters, advisory signals and review bucket | Existing ranking, limited by captured fields |
| First run | Blank, local résumé or synthetic demo | Chromium desktop and mobile layouts |
| Résumé proposals | Local PDF/DOCX worker and hash-addressed versions | No OCR or automated verification |
| Migration | Dry run, reservation, atomic copy and integrity check | Disposable databases only |
| Local integration | Chat filters, company hints, matching and scratch preparation | No real provider or external action |

See [onboarding](ONBOARDING.md) and [performance comparisons](PHASE_2_PERFORMANCE.md).

## Remaining Phase 3 coverage

| Surface | Implemented and verified locally | Limits and disabled operations |
| --- | --- | --- |
| Overview | Local name when confirmed, greeting, configured time zone, schedule and review totals, priorities, profile status, recent activity and manual refresh | Missing identity and unknown score remain absent. No inferred inbox or portal status |
| Discovery and Saved | Search, eight-item pages, sort, advanced filters, comparison, detail, named search CRUD and versioned bookmark selection | Personal query text stays out of URLs. No saved-search scheduler or live crawl |
| Companies | Search and grouped listings with recorded application, contact and outreach status | Unknown contact status grants no permission. No enrichment |
| Applications | Board and list, filters, details, existing history, confirmed manual changes via keyboard or drop | Only existing eligible submitted assisted records can progress. No execution or claimed delivery |
| Calendar | Agenda and month, date selection, interview, deadline or assessment creation and zone preview | From today. No calendar synchronization, reminders or new action schedule |
| My profile | Blank, résumé or explicit read-only example, proposal review, editing, multiple availability windows, preferences, progress, revision restore and local base choice | Existing API facts and professional links. No OCR or unsolicited generation |
| Settings | Account view, theme, reduced transitions, readiness, privacy, reviews, STOP display and legacy access | Reported configuration is distinct from a successful provider operation |
| Assistant | Quick, docked, expanded and mobile, search and manage history, record references, local answers, comparison with evidence and draft preview | Nonstreaming, bounded history. External actions blocked. Live model and contact approval remain separate |
| Original frontend | Authenticated entry, context, legacy reviews, existing execution controls and workflows retained | Existing grants and checks still required. No operational execution tested |

**Implemented but partially verified** covers arbitrary operator data mixes, hardware keyboards with IME, screen readers and physical devices. The separate MVP launcher requires local configuration. **Demonstration only** covers Vite samples and the explicitly selected onboarding example. **Disabled** includes sends, live AI, external application submission and scheduling in Aurora. **Deferred** includes provider work, advanced agent behavior, OCR and other missing upstream services. **Blocked** applies to invalid or stale authorizations, pending reconciliation and unverified outcomes. No bypass is offered.

## R5 · Matching status

| Feature | Verified locally | Remaining boundary |
|---|---|---|
| Discover, structured saved searches, chat, inactive preview | Shared admission, explanations, missing evidence, grouped pages, comparison, reversible workspace feedback and profile change checks | The local grammar covers supported phrases. Inspect parsed fields and use the structured form for other constraints. |
| Eligibility and scoring | Deterministic production keyword, isolated keyword retrieval, BM25, separate priority and readiness, strict unit checks and negative controls | Small synthetic judgment set. No independent quality guarantee or change of default. |
| Optional model retrieval | Disabled and absent-asset fallback, bounded cache, fusion and reranking mechanics with simulated encoders | Real MiniLM, hybrid, reciprocal rank fusion and cross-encoder inference remain unverified. No weights installed. |
| External actions | Existing permission checks, STOP and holds preserved | The spent FreeHire pilot stays closed. Enterpret remains pending. No new activation. |

See [R5A matching](R5A_MATCHING_CONTRACT.md) and [R5B evaluation](R5B_RANKING_EVALUATION.md).

## R6 · Local assistant capabilities

| Capability | Implemented and checked | Boundary |
| --- | --- | --- |
| Conversation and evidence | Authenticated saved threads, R5 filters, stable references, grouped results, source checks, previews and restart on desktop and mobile | Latest 60 shared turns, no independent catalogue or lasting grant |
| Tool use | Typed plans, deterministic reads, review handoffs, bound previews, cancellation, private outcomes and optional LangGraph execution | Real graph with simulated proposals in evaluation. No model inference or new execution capability |
| Provider contracts | Synthetic public-only and local recording doubles, existing authorized typed-chat checks | Live providers and pinned local model quality remain unverified |
| Recovery | Receipts, version conflicts, owner checks, revocation and existing STOP, reconciliation and outbox protection | Never infer submission, retry an uncertain send or resume a consequential step |

See [R6A interaction](R6A_CONVERSATIONAL_ASSISTANT.md) and [R6B verification and rollback](R6B_ASSISTANT_EVALUATION.md).

## R7A · [Outreach](R7A_OUTREACH_REVIEW.md)

Private review and role links work in connected Aurora. Verification uses synthetic evidence and two fixture PDF versions. Unsupported claims and search proposals cannot authorize a send.

## R7B · [Outreach](R7B_CONTROLLED_HANDOFF.md)

Disposable simulation supports exact approval, separate execution, explicit pre-intent recovery and reconciliation. Ordinary connected mode remains draft only. Acceptance alone creates no delivery or submission evidence.

## R7C · [Outreach](R7C_REPLY_MONITORING.md)

Simulated acceptance, reply, bounce and follow-up suppression remain distinct from application and interview metrics. The desktop and mobile timeline links to dashboard, calendar, applications and role views. Synthetic weekday and all-days controls each exercised two permitted child operations. No live mailbox integration was enabled.

## R8A · [Résumé Studio](R8A_EVIDENCE_LIBRARY.md)

Local evidence review verified on two synthetic layouts. Repository transport remains disabled. No OCR.

## R8B · [Résumé Studio](R8B_TAILORING.md)

Constrained local wording, project and skill order, review controls and version recovery verified with synthetic data. No hosted model or ATS prediction.

## R8C · [Résumé Studio](R8C_EXPORTS_AND_HANDOFF.md)

Local, verified on fictional data. Saved versions export as PDF, DOCX, plain text and XeLaTeX. Exact attachment history requires retained package evidence. Changing an editable R7 attachment requires another review. PDF and compiled XeLaTeX were visually checked. DOCX structure and links passed, Word layout is unverified. Object storage was exercised only with a recorder. CAREERPILOT_AURORA_STUDIO=0 keeps historical access and turns off new generation.

## R9 · [Local queue and recovery](R9_WORKERS_AND_RECOVERY.md)

F65 now supports authenticated, inspectable background imports, Studio exports, private digest creation, safe recovery and a synchronous rehearsal-only executor boundary. The default is off. Inline, bounded local and eager memory transport tests passed. Actual Redis transport, independent service redelivery, production throughput and live execution are unverified. F37–F39 and application and outreach ledgers keep their existing controls.

## R10A · [Automations](R10A_AUTOMATION_BUILDER.md)

Local editor and preview available behind CAREERPILOT_AUTOMATIONS. No automatic activation.

## R10B · [Automations](R10B_TRIGGER_AND_RECOVERY.md)

Local trigger integration and R9 worker verified with a test clock. Only a server fixture can mark a rule eligible. Recurrence remains inactive.

## R10C · [Automations](R10C_AUTOMATION_JOURNEY.md)

Desktop and mobile support inactive rules, preview, manual simulation, Local jobs, private digest and isolated enquiry or CV review. Synthetic trigger only. Redis transport, standalone member worker and n8n execution remain unverified. No live discovery, approval, attachment or dispatch.

## R11A · [Local checkpoint](R11A_CALENDAR_AND_ACTIONS.md)

Local agenda, month and inbox available with CAREERPILOT_AGENDA=1. Unset to return to the previous view. Google mapping verified only by recording fake.

## R11B · [Local checkpoint](R11B_INTERVIEW_PREPARATION.md)

Opt in with CAREERPILOT_PREPARATION and CAREERPILOT_AGENDA. Local practice and recorded rehearsal verified. No live assessment, remote model or calendar write.

## R11C · [Local checkpoint](R11C_ANALYTICS_AND_DIGESTS.md)

**Private analytics and reviews** are opt-in. The report separates supported applications, verified acceptances, observed responses, confirmed rounds and pending results. Select a metric to see records and breakdowns. Daily and weekly reviews use the member-scoped R9/R10 rehearsal path. No new scheduler, automatic contact, external telemetry or worker privilege. Disable CAREERPILOT_REPORTS to remove the reporting paths while preserving prior records. See the checkpoint for scope, SQL and coverage limits.

## R12A · [Local checkpoint](R12A_IDENTITY_AND_WORKSPACES.md)

Local student identity uses CAREERPILOT_STUDENT_LAB=1 plus explicit disposable host wiring. Authentication by real providers remains unverified. Disable the host to retain legacy launchers.

## R12B · [Local checkpoint](R12B_WORKER_AUTHORIZATION.md)

Independent Python consumer, private notices and résumé export verified locally. Redis, container delivery and scheduler activation remain outside this proof.

## R12C · [Local checkpoint](R12C_EVALUATION_AND_CI.md)

Local diagnostics and offline quality gates report counts, known formatting findings and unavailable integrations. CI has local validation only.

## R12D · [Local checkpoint](R12D_RELEASE_READINESS.md)

The sanitized matrix in evaluation/capabilities_r12.json preserves 89 requirement and 182 capability identifiers. Local, simulated, partial, unavailable and external outcomes are distinguished in the readiness report.
