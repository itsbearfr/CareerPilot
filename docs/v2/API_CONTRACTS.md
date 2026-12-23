# API, state and workflow contracts

## Phase 1 additive read query

`POST /api/product/opportunities/query` adds one route (69 explicit definitions total).
It uses the existing loopback Host, session cookie, expiry, same-origin, body limits and
sanitized-error middleware in every product host mode. Campaign/workspace machine keys
cannot access it. No middleware bypass or execution endpoint was introduced.

Body: `BrowserQuery`, frozen with extra fields forbidden. `view` is product/workspace;
text/company/role/location are bounded strings; track retains existing names;
scope is all/active/saved/dismissed;
work_mode/stipend/duration/eligibility retain existing categorical filters; min_score is
finite; page >= 1; page_size 1–200 (default 8); optional expected_version >= 1.
Defaults preserve current UI behavior; it does not add monthly-pay or semantic ranking.

Response: `version`, `items` (unchanged legacy projected row shape), parallel `identities`,
`total`, `page`, `pages`. Identity entries retain canonical_id, source, board, external_id,
fixture classification, database_id, original/canonical URLs, legacy_key and exact aliases.
No new IDs are written into persisted records or the old `/api/product` response.

Unauthorized access returns 401; wrong Host/Origin 403; invalid/unknown fields 422
`invalid_request_schema`; mismatched requested version 409 `stale_version_reload`.
The query reads planning state without creating it or acquiring its write lock, and can
refresh the existing read-only catalogue. It never invokes discovery, models, preparation,
reservations or transport. UI stale-read recovery performs one complete snapshot reload;
it never retries a mutation or external action. Historical contracts below remain intact.

Baseline `d1ea084b6347c0fa12b77b518a29bb863c726258`. The source has 68 explicit route
definitions. Router mounting creates additional effective paths; static mounts and
framework-generated OpenAPI/docs routes are not included in that count. No `/api/v2`
endpoint was introduced in Phase 0.

## Authentication and errors

Discovery host: constant-time `X-API-Key`, except `/health` and `/ready`. Invalid key
returns 401 `{"detail":"Valid X-API-Key required"}`. Schema validation returns 422
`{"detail":"Invalid request schema"}` without rejected input. Database errors return
503 `{"detail":"Database unavailable"}`. Unknown configured source returns 404;
busy source 409; cooldown 429; source failure 502. Every response gets `X-Request-ID`.

Dashboard: exact loopback Host, same-origin non-GET requests, allowed GET/POST/PUT,
bounded Content-Length, session expiry and scoped machine-key rules precede handlers.
Failures include 403 `loopback_host_required` / `same_origin_required`, 401
`local_login_required`, 405 `method_not_allowed`, 413 `bounded_request_required`,
422 `invalid_request_schema`, 409 safe domain conflict codes and sanitized 500
`local_operation_failed_check_health`. Production review limits accessible API prefixes.
Assistant upload streams additionally enforce actual bytes, independent of declared length.

`/login` accepts `{"token":"<private bootstrap token>"}` and rotates `cp_local`.
Its historical success body is `{"mode":"local_simulation","live_enabled":false}`,
including the shared factory's other host modes; do not use that label as execution authority.
Never store the bootstrap/cookie in snapshots. See [compatibility](COMPATIBILITY.md).

## Representative deterministic payloads

The committed fixture is `backend/tests/fixtures/v2_baseline.json`; its fixed clock is
`2026-12-17T10:00:00+00:00`. `test_v2_baseline.py` verifies payload/error, matching,
identity-alias, product-versus-chat and migration-head contracts.

```json
{"source_id":"demo-greenhouse"}
```

`POST /discovery` response fields: `run_id`, `source_id`, `mode`, `received`, `inserted`,
`updated`, `skipped`. IDs/timestamps are generated and must be normalized explicitly in
snapshots. Supplemental evidence is fetched separately. `GET /jobs` returns an array of
normalized source fields plus integer `id` and `last_seen_at`; `source_metadata` is excluded.
`limit` defaults to 50, maximum 200; `offset` defaults to zero; fixture filter is optional.

```json
{"action":"save","expected_version":1,"payload":{"key":"<legacy company/URL digest>"}}
```

Product mutations require current version and preserve saved/dismissed/package identities.
A stale version produces 409 `{"detail":"stale_version_reload"}`; no write is admitted.
`GET /api/product` retains `version`,
planning JSON, `jobs`, `catalog_status`, `profile`, `history`, `live_enabled`,
`production_review`, `production_capacity`, `production_outreach_stop`, `operational_status`,
`production_status_source`, `policy` and `independent`. Do not treat planning STOP or
`live_enabled` as the authoritative execution STOP.

```json
{"question":"Find Python internships in India","conversation_id":"phase0-chat-0001"}
```

Assistant chat accepts `question` (1–3,000 characters), optional `context_id`, `operation_id`
and `conversation_id`; IDs retain their existing validation. Answers vary by mode:
catalog_query, clarification, local_candidate_comparison, authoritative_backend_query,
outreach_command, provider result or explicit fallback. Conversation history/context and
source citations remain scoped. The baseline fixture preserves five product rows versus
two eligible-for-display chat rows, with fresh versus recheck labels. It does not claim
that the current free-text query implements Phase 5's numeric salary filter.

Application snapshot fields include application/candidate/campaign/job IDs, company/title,
URL, owner, status, version, mode, blockers, next_action, package_hash/ref, eligibility,
score, resume_version and created/updated/submitted timestamps. `Command` adds `event_id`,
`expected_version`, `actor`, `action`, and action-specific fields. Changing a package
invalidates the old approval. An unproven result cannot transition directly to submitted.

```mermaid
stateDiagram-v2
  discovered --> evaluating
  evaluating --> eligible
  evaluating --> ineligible
  evaluating --> needs_information
  eligible --> prepared
  prepared --> approved: exact package approval
  approved --> processing: owner claim and lease
  processing --> submitted: verified receipt
  processing --> needs_verification: uncertain outcome
  processing --> blocked
  processing --> failed
  needs_verification --> submitted: evidence reconciliation
  needs_verification --> failed: verified non-submission
  submitted --> assessment
  submitted --> interview
  submitted --> rejected
  submitted --> offer
  submitted --> closed
```

This diagram shows the principal path; `applications/domain.py:TRANSITIONS` is authoritative
for all allowed edges. Protected edges also need their dedicated command and evidence.
Existing stale/replay/uncertainty tests are `test_application_postgres`,
`test_browser_submission` and `test_controlled_outreach_executor`; they cover interrupted
intent, lost acknowledgement and restart reconciliation.

Outreach snapshots retain `operation_id`, `status`, `delivery`, `receipt`, `package_hash`.
Reserved → dispatching is committed before transport. Uncertain intent remains held;
`status=accepted` and verified provider IDs still do not assert delivery. Chat request replay
returns the prior result or `reconciliation_required`, `sent:null`,
`replayed_without_dispatch:true`; it never automatically makes another provider call.

## n8n contracts (all four exports inactive)

| Export | Trigger and request | Credential / replay requirements |
| --- | --- | --- |
| `discovery.json` | manual or daily 09:00; POST `http://api:8000/discovery`, JSON `{"source_id":"demo-greenhouse"}`, timeout 180000 ms | `httpHeaderAuth` reference; existing source locks/cooldown |
| `campaign.json` | manual or hourly; POST environment `CAREERPILOT_CAMPAIGN_ENDPOINT`, no supplied body, timeout 600000 ms | header auth plus Origin from `CAREERPILOT_PRIVATE_ORIGIN`; canonical host lock/cooldown and domain authority |
| `outreach_sandbox.json` | POST `/communications/sandbox/outreach`, POST `/dispatch/{{$json.outbox_id}}`, GET `/outbox/{{$json.outbox_id}}` on sandbox host | mock draft only; outbox identity retained; timeout 30000 ms |
| `responses_sandbox.json` | two POSTs `/communications/sandbox/monitor` to verify poll deduplication | mock mailbox, authenticated header reference; timeout 30000 ms |

Workflow credential references are not exported credentials. Import does not authorize
activation. The current hourly host deduplicates through its lock/cooldown and canonical
operations; a general rule-revision/scheduled-occurrence run identity is Phase 10 work.

The campaign chat `Prepare` request inherits `Preview` (`count` 1–20, default 1; optional
`target` up to 150 characters) and adds a validated 16–100 character `operation_id`.
`Request` further adds a 64-character hexadecimal `selection_hash`. These inherited fields
must remain intact even though only directly declared model fields appear in the table.

## Full source route inventory

Request annotations below are taken from the actual handlers. `Request` means raw/body/header
handling described above, not an arbitrary JSON model. Common errors/auth remain applicable.
Sandbox routers mount at the listed prefix on the discovery host and under an additional
`/api` prefix on the dashboard; production-review middleware blocks their synthetic paths.

| Method | Path (including router prefix) | Request / query signature | Source handler |
| --- | --- | --- | --- |
| POST | `/sandbox/applications` | `body: CreateRequest` | `backend/app/applications/api.py:31` `create` |
| GET | `/sandbox/applications` | `limit: int=Query(50, ge=1, le=200), offset: int=Query(0, ge=0), status: Status \| None=None, owner: Owner \| None=None` | `backend/app/applications/api.py:39` `applications` |
| GET | `/sandbox/applications/{application_id}` | `application_id: str` | `backend/app/applications/api.py:54` `details` |
| POST | `/sandbox/applications/{application_id}/commands` | `application_id: str, body: Command` | `backend/app/applications/api.py:98` `command` |
| POST | `/sandbox/queue/sync` | `none` | `backend/app/applications/api.py:106` `sync` |
| GET | `/sandbox/queue/conflicts` | `limit: int=Query(50, ge=1, le=200)` | `backend/app/applications/api.py:110` `conflicts` |
| GET | `/sandbox/queue/pending` | `limit: int=Query(50, ge=1, le=200)` | `backend/app/applications/api.py:127` `pending` |
| PUT | `/integration-sandbox/budgets/{budget_id}` | `budget_id: str, body: ConfigureBudget` | `backend/app/applications/budget_api.py:46` `put` |
| GET | `/integration-sandbox/budgets/{budget_id}` | `budget_id: str` | `backend/app/applications/budget_api.py:54` `get` |
| POST | `/integration-sandbox/budgets/{budget_id}/reservations` | `budget_id: str, body: ReserveBudget` | `backend/app/applications/budget_api.py:74` `post` |
| POST | `/integration-sandbox/budgets/reservations/{reservation_id}/resolve` | `reservation_id: str, body: ResolveBudget` | `backend/app/applications/budget_api.py:82` `resolve` |
| GET | `/api/product/assistant` | `none` | `backend/app/assistant/api.py:112` `overview` |
| POST | `/api/product/assistant/chat` | `body: Chat` | `backend/app/assistant/api.py:155` `chat` |
| POST | `/api/product/assistant/upload` | `request: Request` | `backend/app/assistant/api.py:161` `upload` |
| POST | `/api/product/assistant/jd` | `body: TextSource` | `backend/app/assistant/api.py:172` `paste` |
| POST | `/api/product/assistant/base` | `body: Approval` | `backend/app/assistant/api.py:196` `base` |
| POST | `/api/product/assistant/generate` | `body: Generate` | `backend/app/assistant/api.py:200` `generate` |
| GET | `/api/product/assistant/explain` | `job_id: str` | `backend/app/assistant/api.py:204` `explain` |
| GET | `/api/product/assistant/documents/{key}` | `key: str` | `backend/app/assistant/api.py:208` `document` |
| GET | `/api/product/assistant/download/{key}/{kind}` | `key: str, kind: str` | `backend/app/assistant/api.py:215` `download` |
| GET | `/api/product/assistant/operations` | `none` | `backend/app/assistant/api.py:228` `operations` |
| GET | `/api/product/assistant/alerts` | `none` | `backend/app/assistant/api.py:232` `alerts` |
| POST | `/api/product/assistant/alerts` | `body: Notice` | `backend/app/assistant/api.py:241` `notice` |
| POST | `/api/workflows/outreach-preview` | `body: Preview` | `backend/app/campaigns/chat_outreach.py:316` `preview` |
| POST | `/api/workflows/outreach-prepare` | `body: Prepare` | `backend/app/campaigns/chat_outreach.py:320` `prepare_request` |
| POST | `/api/workflows/outreach-request` | `body: Request` | `backend/app/campaigns/chat_outreach.py:324` `request` |
| POST | `/api/workflows/autonomous-cycle` | `none` | `backend/app/campaigns/product_host.py:232` `run_once` |
| POST | `/login` | `request: Request` | `backend/app/dashboard/api.py:254` `login` |
| GET | `/` | `none` | `backend/app/dashboard/api.py:274` `index` |
| GET | `/developer` | `none` | `backend/app/dashboard/api.py:280` `developer` |
| GET | `/api/overview` | `none` | `backend/app/dashboard/api.py:300` `overview` |
| GET | `/api/catalog` | `none` | `backend/app/dashboard/api.py:342` `jobs` |
| GET | `/api/review-packages` | `none` | `backend/app/dashboard/api.py:351` `real_reviews` |
| GET | `/api/worker` | `none` | `backend/app/dashboard/api.py:360` `worker` |
| POST | `/api/worker/stop` | `body: Stop` | `backend/app/dashboard/api.py:364` `stop` |
| POST | `/api/worker/run` | `none` | `backend/app/dashboard/api.py:374` `run` |
| POST | `/api/worker/publish` | `none` | `backend/app/dashboard/api.py:379` `publication` |
| POST | `/api/worker/reconcile/{job_id}` | `job_id: str, body: Reconciliation` | `backend/app/dashboard/api.py:383` `reconciliation` |
| POST | `/api/worker/recover` | `none` | `backend/app/dashboard/api.py:389` `recovery` |
| POST | `/api/prepare` | `body: Prepare` | `backend/app/dashboard/api.py:393` `prepare_fixture` |
| GET | `/api/preview/{application_id}/{portal}` | `application_id: str, portal: Literal['greenhouse', 'lever', 'ashby']` | `backend/app/dashboard/api.py:434` `preview` |
| POST | `/api/approve/{application_id}` | `application_id: str, body: Approval` | `backend/app/dashboard/api.py:444` `approve` |
| POST | `/api/product/discover` | `none` | `backend/app/dashboard/discovery.py:262` `refresh` |
| POST | `/api/independent/run/{job_id}` | `job_id: str` | `backend/app/dashboard/independent.py:208` `run` |
| GET | `/api/independent` | `none` | `backend/app/dashboard/independent.py:222` `status` |
| POST | `/api/independent/baseline` | `body: Baseline` | `backend/app/dashboard/independent.py:226` `local_baseline` |
| POST | `/api/independent/prepare` | `body: Prepare` | `backend/app/dashboard/independent.py:238` `prepare` |
| GET | `/api/independent/preview/{application_id}` | `application_id: str` | `backend/app/dashboard/independent.py:242` `preview` |
| POST | `/api/independent/approve/{application_id}` | `application_id: str, body: Approval` | `backend/app/dashboard/independent.py:246` `approve` |
| GET | `/api/product` | `none` | `backend/app/dashboard/product.py:355` `overview` |
| POST | `/api/product/actions` | `body: Action` | `backend/app/dashboard/product.py:391` `action` |
| GET | `/api/workflows` | `none` | `backend/app/dashboard/workflows.py:57` `overview` |
| GET | `/api/workflows/resume/{job_key}` | `job_key: str` | `backend/app/dashboard/workflows.py:177` `resume_download` |
| POST | `/api/workflows` | `body: Action` | `backend/app/dashboard/workflows.py:215` `action` |
| POST | `/api/workflows/publish-local-audit` | `none` | `backend/app/dashboard/workflows.py:412` `publish` |
| POST | `/api/workflows/campaign-run` | `body: Action` | `backend/app/dashboard/workflows.py:430` `campaign_run` |
| GET | `/health` | `none` | `backend/app/main.py:101` `health` |
| GET | `/ready` | `none` | `backend/app/main.py:105` `ready` |
| GET | `/sources` | `none` | `backend/app/main.py:114` `list_sources` |
| POST | `/matching/preview` | `body: MatchRequest` | `backend/app/main.py:118` `matching_preview` |
| POST | `/discovery` | `body: DiscoveryRequest` | `backend/app/main.py:124` `discovery` |
| GET | `/jobs` | `limit: int=Query(50, ge=1, le=200), offset: int=Query(0, ge=0), is_fixture: bool \| None=None` | `backend/app/main.py:138` `list_jobs` |
| GET | `/discovery/runs/{run_id}/evidence` | `run_id: str` | `backend/app/main.py:150` `source_evidence` |
| POST | `/communications/sandbox/outreach` | `none` | `backend/app/outreach/api.py:37` `prepare_fixture` |
| POST | `/communications/sandbox/dispatch/{outbox_id}` | `outbox_id: str` | `backend/app/outreach/api.py:78` `dispatch_fixture` |
| GET | `/communications/sandbox/outbox/{outbox_id}` | `outbox_id: str` | `backend/app/outreach/api.py:94` `state_fixture` |
| POST | `/communications/sandbox/monitor` | `none` | `backend/app/outreach/api.py:107` `monitor_fixture` |
| GET | `/communications/sandbox/summary` | `none` | `backend/app/outreach/api.py:149` `summary_fixture` |

## Request and response model fields

Fields below preserve declared types/defaults/validation, including inherited strict models.
`StrictModel` rejects unknown fields. Dynamic action payloads are validated by the existing
action dispatcher; their supported actions are listed below.

| Source model | Declared fields |
| --- | --- |
| `backend/app/schemas.py:NormalizedJob` | `source: Literal['greenhouse', 'lever', 'ashby', 'freehire', 'github_tracker'] = 'greenhouse'`; `board: str`; `external_id: str`; `company: str`; `title: str = Field(min_length=1, max_length=500)`; `description: str \| None = None`; `location: str \| None = None`; `work_mode: str \| None = None`; `internship_duration: str \| None = None`; `application_deadline: datetime \| None = None`; `published_at: datetime \| None = None`; `application_url: HttpUrl`; `is_fixture: bool`; `discovered_at: datetime`; `source_metadata: dict = Field(default_factory=dict)` |
| `backend/app/schemas.py:DiscoveryRequest` | `source_id: str = Field(min_length=1, max_length=64)` |
| `backend/app/schemas.py:DiscoveryResponse` | `run_id: str`; `source_id: str`; `mode: Literal['fixture', 'live']`; `received: int`; `inserted: int`; `updated: int`; `skipped: int` |
| `backend/app/matching/schemas.py:Evidence` | `document_id: str`; `snapshot_sha256: str = Field(pattern='^[a-f0-9]{64}$')`; `quote: str = Field(min_length=1, max_length=3000)` |
| `backend/app/matching/schemas.py:Fact` | `value: T \| None = None`; `status: Literal['verified', 'unknown', 'conflicted'] = 'unknown'`; `evidence: list[Evidence] = Field(default_factory=list)` |
| `backend/app/matching/schemas.py:Availability` | `start: Fact[date] = Field(default_factory=Fact)`; `end: Fact[date] = Field(default_factory=Fact)`; `max_hours_per_week: Fact[float] = Field(default_factory=Fact)`; `max_hours_per_day: Fact[float] = Field(default_factory=Fact)`; `duration_months: Fact[int] = Field(default_factory=Fact)` |
| `backend/app/matching/schemas.py:CandidateProfile` | `schema_version: Literal[1] = 1`; `candidate_ref: str = Field(min_length=1, max_length=100)`; `full_name: Fact[str] = Field(default_factory=Fact)`; `contact_email: Fact[str] = Field(default_factory=Fact)`; `degree: Fact[str] = Field(default_factory=Fact)`; `graduation_year: Fact[int] = Field(default_factory=Fact)`; `residence_country: Fact[str] = Field(default_factory=Fact)`; `authorized_countries: Fact[list[str]] = Field(default_factory=Fact)`; `onsite_countries: Fact[list[str]] = Field(default_factory=Fact)`; `skills: Fact[list[str]] = Field(default_factory=Fact)`; `projects: list[Fact[str]] = Field(default_factory=list)`; `availability: dict[str, Availability] = Field(default_factory=dict)` |
| `backend/app/matching/schemas.py:ApprovedAnswer` | `question: str`; `category: Literal['fact', 'adaptable', 'personal_confirmation']`; `answer: Fact[str] = Field(default_factory=Fact)` |
| `backend/app/matching/schemas.py:Campaign` | `schema_version: Literal[1] = 1`; `campaign_id: str`; `track: str`; `timezone: str = 'Asia/Kolkata'`; `domains: list[str] = Field(min_length=1)`; `paid_only: bool = True`; `submission_owner: Literal['bear'] = 'bear'`; `mode: Literal['read_only'] = 'read_only'`; `weights: dict[str, int] = Field(default_factory=lambda: {'skills': 30, 'domain': 25, 'education': 20, 'availability': 15, 'growth': 10})` |
| `backend/app/matching/schemas.py:JobRequirements` | `job_ref: str`; `description: str = Field(min_length=1, max_length=30000)`; `requirements_reviewed: bool = False`; `unresolved_requirements: list[str] = Field(default_factory=list)`; `evidence: dict[str, str] = Field(default_factory=dict)`; `is_internship: bool \| None = None`; `domain: str \| None = None`; `paid: bool \| None = None`; `is_open: bool \| None = None`; `deadline: date \| None = None`; `work_mode: Literal['remote', 'onsite', 'hybrid'] \| None = None`; `work_country: str \| None = None`; `remote_countries: list[str] \| None = None`; `remote_worldwide: bool = False`; `requires_existing_work_authorization: bool \| None = None`; `degrees: list[str] \| None = None`; `graduation_years: list[int] \| None = None`; `start: date \| None = None`; `end: date \| None = None`; `hours_per_week: float \| None = Field(default=None, gt=0, le=168)`; `hours_per_day: float \| None = Field(default=None, gt=0, le=24)`; `duration_months: int \| None = Field(default=None, gt=0, le=24)`; `mandatory_skills: list[str] = Field(default_factory=list)`; `preferred_skills: list[str] = Field(default_factory=list)`; `growth_evidence: str \| None = None` |
| `backend/app/matching/schemas.py:MatchRequest` | `candidate: CandidateProfile`; `campaign: Campaign`; `job: JobRequirements`; `as_of: date`; `duplicate_known: bool \| None = None` |
| `backend/app/matching/schemas.py:Check` | `name: str`; `outcome: Literal['pass', 'fail', 'unknown']`; `reason: str` |
| `backend/app/matching/schemas.py:ModelAssessment` | `eligibility: Status`; `technical_alignment: int = Field(ge=0, le=100)`; `relevant_projects: list[str]`; `missing_qualifications: list[str]`; `mandatory_requirements: list[str]`; `preferred_requirements: list[str]`; `evidence: list[str] = Field(min_length=1)`; `recommended_next_action: Literal['review', 'skip', 'prepare_for_review']` |
| `backend/app/matching/schemas.py:MatchResult` | `eligibility: Status`; `checks: list[Check]`; `score: int \| None`; `score_breakdown: dict[str, int]`; `missing_skills: list[str]`; `next_action: Literal['review', 'skip', 'prepare_for_review']`; `advisory_model: ModelAssessment \| None = None`; `model_error: str \| None = None`; `mode: Literal['read_only'] = 'read_only'`; `submission_owner: Literal['bear'] = 'bear'`; `evaluated_at: datetime` |
| `backend/app/applications/domain.py:NewApplication` | `candidate_ref: str = Field(pattern='^sandbox-[a-z0-9_-]{1,80}$')`; `campaign_ref: str = Field(min_length=1, max_length=100)`; `job_key: str = Field(pattern='^sandbox:[A-Za-z0-9:_-]{1,180}$')`; `company: str = Field(min_length=1, max_length=200)`; `title: str = Field(min_length=1, max_length=500)`; `application_url: str = Field(max_length=2048)`; `owner: Owner = Owner.BEAR`; `mode: Literal['sandbox'] = 'sandbox'` |
| `backend/app/applications/service.py:PreparationInput` | `bundle: dict`; `snapshots: dict`; `job: JobRequirements`; `family: Literal['ai', 'sde']`; `resumes: list[Resume]`; `questions: list[Question]`; `duplicate_checked: bool = False` |
| `backend/app/applications/service.py:Receipt` | `application_id: str`; `attempt_id: str`; `kind: Literal['employer_receipt', 'verified_not_submitted']`; `reference: str = Field(pattern='^sandbox://evidence/[a-zA-Z0-9/_-]+$')`; `receipt_id: str = Field(min_length=1, max_length=100)`; `artifact_sha256: str = Field(pattern='^[a-f0-9]{64}$')`; `captured_at: datetime`; `verified: bool = False`; `simulated: Literal[True] = True` |
| `backend/app/applications/service.py:Command` | `event_id: str = Field(pattern='^[a-zA-Z0-9:_-]{1,80}$')`; `expected_version: int = Field(ge=1)`; `actor: Owner`; `action: Literal['transition', 'prepare', 'approve', 'assign', 'claim', 'result', 'expire', 'resolve']`; `target: Status \| None = None`; `owner: Owner \| None = None`; `preparation: PreparationInput \| None = None`; `package_hash: str \| None = None`; `attempt_id: str \| None = None`; `outcome: Literal['submitted', 'failed', 'blocked', 'uncertain'] \| None = None`; `evidence: Receipt \| None = None`; `confirmed_no_submission: bool = False`; `reason: str = Field(default='', pattern='^[a-z0-9_:-]{0,100}$')` |
| `backend/app/applications/api.py:CreateRequest` | `event_id: str = Field(pattern='^[a-zA-Z0-9:_-]{1,80}$')`; `application: NewApplication` |
| `backend/app/applications/budget_api.py:ConfigureBudget` | `limits: Limits`; `expected_version: int = Field(ge=0)` |
| `backend/app/applications/budget_api.py:ReserveBudget` | `kind: Kind`; `work_key: str = Field(pattern='^sandbox:[a-zA-Z0-9:_-]{1,180}$')`; `owner: Owner` |
| `backend/app/applications/budget_api.py:ResolveBudget` | `status: str`; `evidence: str = Field(pattern='^sandbox://[a-zA-Z0-9/_-]{1,200}$')`; `manual: bool = False` |
| `backend/app/assistant/api.py:Chat` | `question: str = Field(min_length=1, max_length=3000)`; `context_id: str \| None = Field(default=None, max_length=2000)`; `operation_id: str \| None = Field(default=None, pattern='^[a-zA-Z0-9_-]{16,100}$')`; `conversation_id: str \| None = Field(default=None, pattern='^[a-zA-Z0-9_-]{16,100}$')` |
| `backend/app/assistant/api.py:Approval` | `document_id: str = Field(pattern='^[a-f0-9]{64}$')`; `sha256: str = Field(pattern='^[a-f0-9]{64}$')`; `reviewed_changes: bool = False` |
| `backend/app/assistant/api.py:Generate` | `job_id: str = Field(min_length=1, max_length=2000)`; `operation_id: str = Field(min_length=8, max_length=100)` |
| `backend/app/assistant/api.py:TextSource` | `title: str = Field(min_length=1, max_length=160)`; `text: str = Field(min_length=30, max_length=80000)` |
| `backend/app/assistant/api.py:Notice` | `action: str = Field(pattern='^(test\|acknowledge\|preferences\|claim)$')`; `id: str = Field(default='', max_length=200)`; `hours: list[int] = Field(default_factory=lambda: [24, 1], max_length=4)` |
| `backend/app/dashboard/api.py:Prepare` | `operation_id: str = Field(pattern='^[a-f0-9]{32}$')`; `portal: Literal['greenhouse', 'lever', 'ashby']`; `family: Literal['ai', 'sde'] = 'ai'` |
| `backend/app/dashboard/api.py:Approval` | `expected_version: int = Field(ge=1)`; `package_hash: str = Field(pattern='^[a-f0-9]{64}$')`; `preview_hash: str = Field(pattern='^[a-f0-9]{64}$')`; `portal: Literal['greenhouse', 'lever', 'ashby']`; `action: Literal['preview', 'local_mock_submit'] = 'preview'` |
| `backend/app/dashboard/api.py:Stop` | `stopped: bool`; `expected_generation: int` |
| `backend/app/dashboard/api.py:Reconciliation` | `expected_version: int = Field(ge=1)` |
| `backend/app/dashboard/independent.py:Prepare` | `operation_id: str = Field(pattern='^[a-f0-9]{32}$')` |
| `backend/app/dashboard/independent.py:Baseline` | `simulated: Literal[True]`; `contained: bool`; `outstanding: int \| None = Field(default=None, ge=0, le=10000)`; `evidence_sha256: str = Field(pattern='^[a-f0-9]{64}$')` |
| `backend/app/dashboard/independent.py:Approval` | `expected_version: int = Field(ge=1)`; `attended: AttendedApproval` |
| `backend/app/dashboard/product.py:Action` | `action: str`; `expected_version: int = Field(ge=1)`; `payload: dict = Field(default_factory=dict)` |
| `backend/app/dashboard/workflows.py:Action` | `action: str`; `expected_version: int = Field(ge=1)`; `payload: dict = Field(default_factory=dict)` |
| `backend/app/campaigns/chat_outreach.py:Preview` | `count: int = Field(default=1, ge=1, le=20)`; `target: str = Field(default='', max_length=150)` |

## Existing action dispatchers

- `backend/app/dashboard/product.py`: `action in {'save', 'dismiss'}`; `action in {'save', 'dismiss', 'restore', 'prepare'}`; `action == 'restore'`; `action == 'save'`; `action == 'preferences'`; `action == 'planning_stop'`; `action in {'prepare', 'plan_cycle'}`; `action == 'plan_cycle'`; `action == 'prepare'`
- `backend/app/dashboard/workflows.py`: `body.action == 'assisted_prepare'`; `body.action == 'accept_review'`; `body.action == 'report_result'`; `body.action == 'confirm_answer'`; `body.action == 'review_response'`; `body.action == 'writing'`; `body.action == 'extract'`; `body.action == 'deadline'`; `body.action == 'campaign_config'`; `body.action == 'model_preferences'`; `body.action == 'semantic_rank'`

## CLI surface inventory

All existing argument declarations are retained unchanged. Operator scripts remain private-configuration
dependent; these declarations are not permission to execute them.

| Script | Argument declaration |
| --- | --- |
| `scripts/browser_worker.py:20` | `parser.add_argument('command', choices=['status', 'run-once', 'run-mock', 'reconcile-mock', 'publish-mock', 'recover', 'stop', 'resume'], default='status', nargs='?')` |
| `scripts/browser_worker.py:35` | `parser.add_argument('--execute-local', action='store_true')` |
| `scripts/browser_worker.py:36` | `parser.add_argument('--generation', type=int)` |
| `scripts/browser_worker.py:37` | `parser.add_argument('--job')` |
| `scripts/browser_worker.py:38` | `parser.add_argument('--version', type=int)` |
| `scripts/build_release_candidate.py:73` | `parser.add_argument('--audit-only', action='store_true')` |
| `scripts/build_release_candidate.py:74` | `parser.add_argument('--version', help='Version label such as 1.0.0; no publication implied')` |
| `scripts/build_release_candidate.py:75` | `parser.add_argument('--repository', action='store_true', help='Extract a new clean private tree')` |
| `scripts/campaign_control.py:14` | `parser.add_argument('action', choices=['stop'])` |
| `scripts/campaign_control.py:15` | `parser.add_argument('--execute', action='store_true')` |
| `scripts/controlled_outreach.py:43` | `parser.add_argument('action', nargs='?', default='plan', choices=['plan', 'baseline', 'arm', 'stop', 'optout', 'hold', 'import', 'reserve', 'execute', 'status', 'recover', 'reconcile', 'delivery'])` |
| `scripts/controlled_outreach.py:63` | `parser.add_argument('--request', required=True, help='Private JSON; see verification documentation')` |
| `scripts/controlled_outreach.py:66` | `parser.add_argument('--output', required=True)` |
| `scripts/controlled_outreach.py:67` | `parser.add_argument('--commit', action='store_true', help='Explicitly mutate the provisioned journal')` |
| `scripts/controlled_outreach.py:70` | `parser.add_argument('--live', action='store_true', help='Explicit provider access; never default')` |
| `scripts/controlled_outreach.py:73` | `parser.add_argument('--client-json', help='Existing authorized Desktop client file')` |
| `scripts/first_application_pilot.py:31` | `parser.add_argument('--request', help='Private JSON: event_id, expected_version, action, payload')` |
| `scripts/first_application_pilot.py:34` | `parser.add_argument('--asset', help='Exact separately authorized local PDF; no download')` |
| `scripts/first_application_pilot.py:35` | `parser.add_argument('--output', required=True)` |
| `scripts/inspect_passive_dynamic.py:21` | `parser.add_argument('--execute-approved', action='store_true')` |
| `scripts/inspect_passive_dynamic.py:22` | `parser.add_argument('--owned-child', action='store_true', help=argparse.SUPPRESS)` |
| `scripts/inspect_phase5d.py:21` | `parser.add_argument('--execute-approved-static', action='store_true')` |
| `scripts/inspect_phase5d.py:22` | `parser.add_argument('--owned-child', action='store_true', help=argparse.SUPPRESS)` |
| `scripts/local_mvp.py:82` | `p.add_argument('--initialize-disposable', action='store_true')` |
| `scripts/local_mvp.py:83` | `p.add_argument('--serve', action='store_true')` |
| `scripts/local_mvp.py:84` | `p.add_argument('--production-review', action='store_true', help='Separately approved existing application ledger at 0005; no migrations or transports')` |
| `scripts/local_mvp.py:89` | `p.add_argument('--port', type=int, choices=range(8011, 8021), default=8013)` |
| `scripts/local_mvp.py:90` | `p.add_argument('--campaign-config', type=Path)` |
| `scripts/local_mvp.py:91` | `p.add_argument('--assistant-workspace', action='store_true', help='Explicitly activate document/chat workspace on the approved campaign host')` |
| `scripts/phase2.py:32` | `parser.add_argument('command', choices=['authorize', 'fetch', 'validate', 'match'])` |
| `scripts/phase2.py:33` | `parser.add_argument('--client', type=Path, default=ROOT / 'private/google-oauth-client.json')` |
| `scripts/phase2.py:34` | `parser.add_argument('--resources', type=Path, default=ROOT / 'private/google-resources.json')` |
| `scripts/phase2.py:35` | `parser.add_argument('--snapshots', type=Path, default=ROOT / 'private/phase2/snapshots.json')` |
| `scripts/phase2.py:36` | `parser.add_argument('--bundle', type=Path, default=ROOT / 'private/phase2/bundle.json')` |
| `scripts/phase2.py:37` | `parser.add_argument('--job', type=Path)` |
| `scripts/phase2.py:38` | `parser.add_argument('--duplicate-checked', action='store_true', help='Only set after checking existing application history')` |
| `scripts/phase2.py:43` | `parser.add_argument('--use-openai', action='store_true', help='Explicit external model request; may incur provider charges')` |
| `scripts/phase3.py:158` | `parser.add_argument('command', choices=['test', 'demo'])` |
| `scripts/phase4.py:158` | `parser.add_argument('command', choices=['test', 'evaluate', 'demo'])` |
| `scripts/phase4.py:159` | `parser.add_argument('--simulate-approved-send', action='store_true', help='Explicitly exercise synthetic approval/lost-ack/reconciliation; never a real email')` |
| `scripts/phase5.py:17` | `parser.add_argument('--portal', choices=['greenhouse', 'lever', 'ashby', 'all'], default='all')` |
| `scripts/phase5.py:18` | `parser.add_argument('--resume', choices=['ai', 'sde'], default='ai')` |
| `scripts/phase5.py:19` | `parser.add_argument('--manual-confirmations', action='store_true')` |
| `scripts/run_discovery_pilot.py:20` | `p.add_argument('--execute-approved', action='store_true')` |
| `scripts/run_discovery_pilot.py:21` | `p.add_argument('--owned-child', action='store_true', help=argparse.SUPPRESS)` |
| `scripts/verify_approved_discovery.py:19` | `parser.add_argument('proposal', choices=['api', 'inventory'])` |
| `scripts/verify_approved_discovery.py:20` | `parser.add_argument('--execute-approved', action='store_true')` |
| `scripts/verify_approved_discovery.py:21` | `parser.add_argument('--owned-child', action='store_true', help=argparse.SUPPRESS)` |
| `scripts/verify_discovery_recovery.py:63` | `p.add_argument('--execute-approved', action='store_true')` |
| `scripts/verify_discovery_recovery.py:64` | `p.add_argument('--owned-child', choices=list(URLS), help=argparse.SUPPRESS)` |
| `scripts/verify_milestone2_public.py:20` | `p.add_argument('--execute-approved', action='store_true')` |
| `scripts/verify_milestone2_public.py:21` | `p.add_argument('--owned-child', action='store_true', help=argparse.SUPPRESS)` |
| `scripts/verify_real_discovery.py:69` | `parser.add_argument('--initialize-review-database', action='store_true')` |
| `scripts/verify_recovery_offline.py:195` | `p.add_argument('--verify-offline', action='store_true')` |

## Opt-in local profile API

All paths below are relative to /api/v2. Existing loopback host, login cookie,
expiry, same-origin write checks and no-store headers apply. Campaign machine keys
do not unlock these paths. This opt-in is refused on the production or campaign host.
JSON writes require a bounded Content-Length up to 1 MiB. Validation returns a
sanitized 422, stale or conflicting commands 409, oversized bodies 413 and
unexpected failures a generic 500. No client-supplied owner or verification fields.

| Method and path | Contract |
| --- | --- |
| GET /profile | Current typed view, or null before creation |
| POST /profile | mode blank, resume or demo and optional IANA timezone |
| PUT /profile | Propose claims, optionally replace one active fact by ID or update timezone |
| POST /profile/review | Atomic decisions with ID, confirm or reject, optional typed correction |
| GET /profile/skills, /profile/projects | Typed facts including their review states |
| GET /profile/evidence, /profile/completeness | Verified evidence only, or missing fields and pending count |
| GET /profile/versions, /profile/compare?first=1&second=2 | Revision summaries or both snapshots with fact changes |
| POST /profile/restore | Copy revision into a new snapshot |
| GET or PUT /preferences | Read or replace the full preferences object |
| GET /preferences/versions | Independent preference history |
| GET or PUT /availability | Read or replace up to 32 windows |
| GET or POST /onboarding | Read or advance step, explicit confirm for completion |
| GET /legacy, POST /migration | Transition preview and dry-run-first backfill |
| POST /search | Browser query plus matches or review bucket, shared order and saved state |

Existing-profile writes require expected_version from the latest view. Every successful
edit returns a new complete view. Search may pin expected_version to reject stale results.
A skill or project is a claim with kind and value. Project details belong under project.
The server assigns identity, source and status. See app/profiles/schemas.py for exact
limits and [migration instructions](MIGRATION_GUIDE.md) for the separate import digest.
Legacy endpoint methods and response shapes remain available.

### Guided onboarding and local preparation

- GET /api/v2/setup returns the authenticated HTML page. Only enabled hosts link to it.
  Static JavaScript and CSS contain no private data or credentials.
- GET /api/v2/readiness reports optional model availability, captured listing count,
  file limit, presence of a separate host projection and local-only integration state.
- POST /api/v2/resumes?expected_version=1 takes raw PDF or DOCX bytes and a URL-encoded
  X-Document-Name header. The actual filename is replaced by a generic local label.
  The existing assistant upload limit also bounds the streamed body. It returns the
  current profile with proposed facts and SHA-256 version references. A duplicate
  checks blob integrity and keeps the same version. The registry remains unapproved.
- POST /api/v2/preview accepts the expected profile version, a legacy job key and an
  optional existing campaign track. It returns a local matching review, verified
  skills, missing evidence, original projection hash when available and preparation
  blockers. Submission authority is always false. Without an existing policy the
  response reports no matching preparation policy. No job preparation command,
  budget reservation, application history or package is written.

A profile view contains version, revision, preference_version, timezone, facts,
windows, preferences, onboarding, completeness, resumes and associations. Version is
the concurrency token. Revision identifies a factual snapshot. Preference_version
identifies the search inputs. All dates are ISO 8601. Instants are normalized to UTC.
The application handles 409 by asking the reader to review or reload. It never
silently resubmits an uncertain command.

## Local Aurora adapter

Only an authenticated, connected simulation host mounts /api/v2/aurora.
The server uses the existing loopback Host and session checks, origin rules,
private errors and no-store responses. Search text is sent in a JSON body.
Requests have no user selector. This workspace has one operator.

| Method and path | Purpose |
| --- | --- |
| GET /api/v2/aurora | Snapshot with source, UTC asOf, timezone, planning version, profileVersion or null, revision, onboarding state, optional confirmed name, track, saved keys, first three roles, active total, events, actions, assisted applications and counts |
| POST /api/v2/aurora/search | Read only. Requires version and profileVersion. Optional scope active or saved, text up to 100 characters, mode empty, remote, hybrid or onsite, and one-based page. Returns items, total, page and pages, eight per page. |
| PUT /api/v2/aurora/bookmark | Requires version, profileVersion, a lowercase 64-hex key and boolean saved. Success returns key, saved and the next planning version. The existing planning transaction records save or unsave. |

The planning and profile versions travel together. Stale versions or an unknown
bookmark key return 409. Invalid fields and types return 422. An expired session
requires a new login. Do not replay a failed write. Reload authoritative state
before another decision. Profile facts, private drafts, raw packages, consent,
URLs and application evidence are excluded except for the narrow display fields
listed in the [scope and source notes](PHASE_3B_REPORT.md).

## Phase 3C–H additions

All Aurora paths below are relative to /api/v2/aurora. Existing local mount and session checks apply to every request, including sensitive reads. No new schema or execution grant. Error messages in Vue use local wording without backend exception text.

| Request | Owner | Result and constraints |
| --- | --- | --- |
| GET root | aurora_data | Local identity, workspace and profile versions, timezone, as-of time, track, completion, selected résumé number, planning flag, available actions, agenda, history, priorities, named searches, assistant capability and bounded role projection |
| POST /search | Catalogue and opportunity services | Eight-row page, stable identity, existing ranking, optional filters and sort. Workspace/profile versions required. No query string with private text |
| POST /companies | Aurora directory | Paged normalized employers, sources and available status summaries. No recipient addresses or permission to contact |
| PUT /bookmark | Existing workspace | Add or remove exactly one key with current versions. Returns effective selection and version |
| PUT /searches | Planning state | Up to 40 named configurations. Save, rename and confirmed removal with version checks. No schedule |
| POST /stage | Assisted service | Application ID and record version, supported target, note and explicit confirmation. Existing transition policy and reporting history remain authoritative |
| GET /assistant | Shared Workspace | At most 60 turns across threads, titles, escaped presentation fields and references. No arbitrary tool invocation |
| POST /assistant | Workspace.change_in | Current version and profileVersion, thread, action, text and optional kind/key context. Ask, rename or delete local history. Reject stale references, preserve legacy turns and return external_action false |

The local workflow endpoint accepts a deadline action with expected_version, title, kind and an instant. The calendar previews the conversion from device time and uses the profile zone for display. Profile revisions, preference history, document previews, base selection and readiness use existing services. A readable upload produces proposals. A reviewed base choice uses the exact document digest. Neither operation grants permission to contact an employer.

A client must not retry a mutation following a timeout. On conflict, reload and inspect the current record. A stale assistant context is detached. Protected reads can be retried explicitly after recovery. Session expiry requires the private sign-in path. Existing external outcomes that are uncertain remain held until reconciled.

## R2A · Local authenticated workspaces

The optional WorkspaceHost resolves the host-issued cp_local session and current membership before selecting a prebound dashboard. Missing or revoked sessions return 401. Conflicting workspace selectors or unavailable privileges return 403. Connected HTML on this host provides an opaque scope stamp. The client echoes it in X-Workspace-Scope and checks the same response header. GET /api/v2/session on the authenticated Aurora host returns active true for an authorized session. A stale stamp requires a fresh document. Existing single-operator clients retain their login and payloads. See [ownership evidence](R2A_WORKSPACE_OWNERSHIP.md).

## R2B · Internal execution contracts

There is no new public action or automatic retry endpoint. An equivalent approved campaign enquiry arriving under another trigger ID returns the original operation snapshot with `replayed_without_dispatch`. Consumers must treat this as a read of the existing outcome. A chat-bound dispatch requires the current user request and command verifier. The application worker may request `resume_pre_effect=True` only for a fenced `awaiting_reclaim` job. A normal start cannot take that job. Unknown outcomes remain held. Result publication and manual reconciliation are independently idempotent. See [execution and recovery](R2B_EXECUTION_RECOVERY.md).

## R4A · Manual board refresh

All paths below are relative to `/api/v2/aurora` on the authenticated connected host. Existing local origin, cookie, private response, scope and R2A membership checks apply. A member never names their database, document directory or account. The frontend rechecks the scope after reading each response. An unavailable session returns 401. A disallowed origin or disabled or unknown source cannot start a request.

| Method and path | Contract |
| --- | --- |
| GET /boards | Server-known boards with id, provider, company, board, region, mode, permitted, canRefresh, reason, status, coverage, lastAttempt, lastSuccess, nextAllowed, error and outcome. A pending operation ID permits cancellation from another authorized tab. Up to 30 recent local vacancy notices. Empty arrays when unconfigured. No provider traffic. |
| POST /boards/refresh | Strict body `{"source":"demo-greenhouse","operation":"00000000-0000-4000-8000-000000000001"}`. Generate a new lowercase UUID per deliberate action. No URL, provider options, credentials, filters or owner fields. An exact replay returns the previous outcome or running status with replayed true. A changed binding, competing refresh, lost fence or cooldown returns 409. Extra input returns 422. |
| POST /boards/cancel | Same two fields for the current operation. Invalidates its write fence. Returns cancelled or 409 if no longer pending. A request already transmitted cannot be recalled. |
| GET /api/v2/aurora and POST /search | The existing overview and bounded discovery pages use the same projected opportunity keys. The overview includes boardAccess and boardWarnings. Board rows add boardLabel, boardRecorded, boardLink and publishedAt alongside the observed time, deadline and availability. |
| GET /assistant | A local recommendation turn includes roleKeys from the persisted selection. These are the same workspace keys used for bookmarks. Existing conversation and approval semantics are unchanged. |

A completed refresh can return HTTP 200 with status failed. Read status and error even on HTTP 200. Success requires complete coverage. Partial results may include useful observations. A failed response never advances lastSuccess. All timestamps are UTC instants localized by Aurora. Source observation and job visibility are different measures. See [R4A evidence](R4A_DISCOVERY_REPORT.md) for counts, budgets and rollback. Existing product discovery, legacy operator routes and manual import contracts remain separate.

## R4B bounded discovery

A dedicated personal host can supply a single operation through `launchOperation` on a board. Submit that value unchanged to the existing refresh endpoint. A normal board still uses a client UUID. Viewing a panel, replaying an operation or reading the assistant cannot initiate retrieval. An expired or spent pilot remains closed.

- `attempts` includes the robots read and failed calls. `requests` counts only listing calls. A failure has no successful catalogue coverage.
- On normalized Greenhouse and FreeHire responses, `received`, `valid`, `skipped`, `qualifying`, `responseCoverage`, `reportedTotal` and `totalStatus` separate provider rows, successful parsing, internship selection and total evidence. Qualifying counts unique source identifiers passing the existing internship and deadline checks. Discover can apply additional local filters.
- `status=sample` with `coverage=bounded_search` means a parsed search page. Skips produce partial status. Missing or ambiguous Greenhouse totals leave coverage unknown. Only proven complete checks advance `lastSuccess`. No omission closes a role.
- FreeHire details expose `upstream` and `employerUrlProvided`, suppress `boardLink` and require independent employer verification. The sample does not grant application authority.

See [R4B readiness](R4B_PILOT_READINESS.md) for the single-use controls and journal failure states.

## R5 · Personal search and optional retrieval

The [matching contract](R5A_MATCHING_CONTRACT.md) defines precedence and [ranking report](R5B_RANKING_EVALUATION.md) defines evaluation limits. The routes below use the existing authenticated /api/v2/aurora workspace and origin checks. No new login, provider, permission or scheduler is involved.

| Method and path under Aurora | Request and result |
|---|---|
| POST /search | Existing workspace search with up to 500 characters. Supported explicit active queries apply personal admission before workspace pagination. Literal browsing, historical bookmarks and existing filters retain their contracts. |
| POST /ranking/interpret | Workspace version and text (1–500 characters). Returns a local Spec for inspection or 422 for unsupported criteria. Does not save a prompt. |
| GET /ranking | Available method names, named specs, ten most recent distinct specs and current reactions keyed by legacy opportunity key. |
| POST /ranking | version and spec are required. Optional profileVersion detects a changed profile. saved_name restores a validated server copy, save_as stores the current spec, remember defaults to true, page starts at 1. A request with remember false and no save_as uses a consistent read snapshot without the writer lock. |
| PUT /ranking/forget | version and name remove one named spec. Empty name clears structured recent history. |
| PUT /feedback | version, key and answer. Allowed values are relevant, wrong location, duplicate, no longer interested and clear. The last value removes a reaction. No ranking or training effect. |
| POST /rules | The existing preview action with an optional profileVersion returns matching rows as well as review, excluded and capped workflow content. Preview is inactive with zero sends. |
| POST /assistant | Prior result order, canonical references, listing fingerprints and profile revision stay in the thread. Compare or choose a position within that selection. Changed evidence can require clarification. |

Example read-only structured search, substituting the current authenticated workspace and profile revisions.

```json
{
  "version": 1,
  "profileVersion": 4,
  "details": true,
  "remember": false,
  "spec": {
    "roles": ["AI", "backend"],
    "country": "India",
    "mode": "remote",
    "graduate": 2028,
    "amount": 25000,
    "period": "month",
    "currency": "INR",
    "unknown_pay": "review",
    "unknowns": "review",
    "limit": 10
  }
}
```

The default response keeps matches, review and excluded. With details true, groups contains these arrays alongside info, profileVersion and spec. The limit applies independently to each group. info returns totals before slicing, zero-based offset, limit, policy, requested method and actual method, plus fallback, revision or rerankFallback when applicable. Inspect the actual method before reporting model results. A stale workspace, stale supplied profile version or missing named spec produces 409. Reload and review the current criteria before resubmitting.

Spec adds authorization, available_from, available_until, unknowns, retrieval option rrf and rerank_k (0–20). Date fields are ISO calendar dates. Other typed fields include roles, required, preferred, locations, country, mode, graduate, minimum_months, employer_type, industry, exclusions via exclude, after, lookback, unpaid, paid_only, amount, currency, period and unknown_pay. Unknown settings accept review, include or exclude. The existing default remains keyword. BM25 is local. MiniLM, legacy hybrid and reciprocal rank fusion require explicit local model selection. An encoder cannot be uploaded or selected by file path.

Each ranked item retains the legacy key, score components, scoreVersion and readiness. Additions include canonicalId, retrievalMethod, fallbackReason and assessment with its policy version, eligibility, technicalFit, preferenceFit, actionPriority, applicationReadiness, pay, evidence and provenance. Each evidence row carries code, state, source, reason and value. Unknowns admitted by policy remain uncertain. The client must never treat any of these fields as authority to act.

## R6 · Private Aurora assistant

The connected client uses the authenticated workspace transport under `/api/v2/aurora`. The owner comes from the server grant. The optional host scope header must still match. Neither a model nor a body field can select a member. The legacy operator chat and its typed-command parser retain their separate grants.

- `GET /assistant` returns titles and the last 60 shared turns. Filter by thread and paginate the retained turns locally. Historical previews do not become action receipts. The response omits telemetry and private execution metadata.
- `POST /assistant` accepts thread, version, profileVersion, text, optional context with kind and key, clear, operation and action. Actions are ask, rename and delete. New clients send a fresh operation UUID for each intended write. Retry identical requests with that ID only after checking history. Acknowledgements carry version and external_action false, plus id when an operation was supplied. The owner-scoped last 120 receipts protect against payload reuse. Preview replay checks the current listing, owner, profile, résumé and content seal. History-only replay never regenerates a draft. A new conversation uses a new opaque thread. Legacy-containing threads cannot be deleted through this route.
- Optional fields on answers include groups, totals, filters, origin, page, sources, profileEvidence, profileVersion, binding, steps, outcome and handoff. Step statuses include complete, clarify, blocked, unavailable and skipped. Partial means a read or preview succeeded before a later step was blocked. A handoff identifies a local screen. It conveys no authority. The client has no API for submitting plans or tool responses.
- `GET /assistant/evidence?turn=…&key=…` resolves a cited listing inside the current workspace. A missing reference returns 404 and a changed source returns 409. The response contains listing text and provenance for inspection with no resource fetch.
- `POST /assistant/cancel` accepts only operation and returns active. It signals an in-flight ask in the same owner and app process. It cannot undo a completed turn. A cancelled or conflicting write returns 409. Timeouts return 408. Invalid bodies return 422. On conflict, reload history, confirm the current context and start a fresh operation only on user intent. No automatic retry after a timeout or scope change.

See [the bounded planner and evaluation](R6B_ASSISTANT_EVALUATION.md) for the budgets, compatibility path and rollback.

## R7A · Aurora outreach

The authenticated local router exposes GET `/outreach` for the scoped queue and POST `/outreach` for read-only inspect or explicit save, propose, pause and withdraw. Mutations require the current version, revision and operation ID. Saving requires the inspected binding. Extra authority fields fail validation. Desk and overview include additive counts and role links. See [verification and rollback](R7A_OUTREACH_REVIEW.md).

## R7B · Aurora outreach

POST `/outreach/simulation` accepts only the current workspace version, key, revision, binding, request operation ID and a decision of approve, simulate, recover or reconcile. The server derives the execution ID. GET never dispatches. Replays return current ledger state. Recovery replaces a reserved claim only. Unknown outcomes require exact recorded evidence. See [verification and rollback](R7B_CONTROLLED_HANDOFF.md).

## R7C · Aurora outreach

POST `/outreach/monitor` accepts only the current workspace version, saved key and poll or reply action in the verified synthetic host. Reply injects a fixed fictional event. An accepted review exposes timeline metadata, decision, source references and proposals. GET is read-only. Cursor updates are transactional and the optional notification adapter has no public endpoint. See [verification and rollback](R7C_REPLY_MONITORING.md).

## R8A · Résumé Studio

Connected GET /api/v2/aurora/studio/library, POST subpaths /inspect (bounded bytes), /review (optimistic profile version) and /repository (disabled recorded reader). No execution permission. CAREERPILOT_AURORA_STUDIO=0 disables the extension. See [verification and rollback](R8A_EVIDENCE_LIBRARY.md).

## R8B · Résumé Studio

GET /api/v2/aurora/studio/draft lists member versions. POST supports open, check, save, reopen and restore. Every write rebuilds the supported text ledger against current evidence. Stale snapshots are historical only. See [verification and rollback](R8B_TAILORING.md).

## R8C · Résumé Studio

GET /api/v2/aurora/studio/export returns retained manifests and exact application and outreach references. POST to the same route accepts a saved version ID and binding, validates new publication and returns the private manifest. GET /api/v2/aurora/studio/export/{uid}/{fmt} checks the retained file, length, digest and current access for pdf, docx, txt or tex. Changed or missing bytes are refused. Existing files stay readable by authorized members during rollback. Only the registered PDF can enter the existing R7 review flow by explicit selection. The optional CAREERPILOT_STUDIO_PRIVATE_OBJECTS adapter defaults off and needs an injected private client. See [verification and rollback](R8C_EXPORTS_AND_HANDOFF.md).

## R9 · Background work

Connected hosts expose the following routes under `/api/v2/aurora`. They inherit the current authentication, workspace, session, origin and no-store protections. See [local workers and recovery](R9_WORKERS_AND_RECOVERY.md) for ownership, delivery, limits and rollback.

| Method and path | Contract |
|---|---|
| GET /jobs | Mode, last broker publication status, unread count, notice snapshot, jobs and optional before cursor. Supply the returned before value to read the next page. At most 20 rows. Disabled hosts return disabled mode, disabled broker and no jobs. |
| POST /jobs/discovery | Same version, batch and exact confirmation from the existing source preview. The worker reloads the private batch and verifies the current workspace version. |
| POST /jobs/documents | Same saved version and binding as Studio publication. Downloads remain under the R8 export routes. |
| POST /jobs/notifications | Snapshot from GET /jobs. Produces a private digest for unread events only. |
| POST /jobs/executor | Existing R7 Decision, only the explicit simulate action in a separately provisioned recording fixture. No send or submission authority. |
| GET /jobs/{id} | Single scoped record. ID, queue, creation timestamp, status, delivery marker, attempts, progress, categorical error, optional count summary, retryAt, cancellable and resumable. |
| POST /jobs/{id}/cancel | Cancel a queued or working safe job. Final and dispatched records refuse cancellation. |
| POST /jobs/{id}/resume or /local | Relay eligible safe work or use the same claim inline. A non-eligible job returns its existing state. Neither command retries an executor request. |

An accepted request returns a job record. Only the authoritative ledger can establish an external outcome. A duplicate returns the same logical identity. Status may be queued, working, dispatched, done, failed, held or cancelled. Disabled endpoints and unknown references return 404. Other responses include 403 for unavailable rehearsal, 409 for invalidated input or capacity and 422 for malformed requests. The pre-existing inventory contract under /tasks remains unchanged. With jobs enabled, /health adds the durable active, failed and held counts to the inventory summary, with the oldest active age and broker publication state. It exposes no job payloads.

## R10A · Automations

Authenticated GET and POST /api/v2/aurora/automations provide templates, scoped rules, compile, preview, save, pause, resume and cancel. Save requires the current version and preview stamp. Restore references a prior revision. The assistant accepts a typed automation proposal with no grant. See [verification and rollback](R10A_AUTOMATION_BUILDER.md).

## R10B · Automations

A dedicated isolated FastAPI app accepts only uid, revision and at on POST /api/workflows/automation-occurrence. Signed-in POST /api/v2/aurora/automations/simulate is a different identity. Both require a verified disposable workspace. Replays return run, job and replay. See [verification and rollback](R10B_TRIGGER_AND_RECOVERY.md).

## R10C · Automations

GET /api/v2/aurora/automations includes scoped run summaries and step status. GET /api/v2/aurora/automations/runs/{run}/reviews reads the private simulation queue. POST there edits an existing enquiry by key and revision with subject and body. No authority, approval or dispatch fields. See [verification and rollback](R10C_AUTOMATION_JOURNEY.md).

## R11A · [Local checkpoint](R11A_CALENDAR_AND_ACTIONS.md)

GET and POST /api/v2/aurora/agenda read local actions and edit by workspace and event revision. GET /agenda/{uid}/event.ics or /selection under the same prefix requires revision and current membership.

## R11B · [Local checkpoint](R11B_INTERVIEW_PREPARATION.md)

POST /api/v2/aurora/preparation supports inspect, generate, task and answer. GET /api/v2/aurora/skills accepts days, geo and role. The current workspace and source revisions are checked on changes.

## R11C · [Local checkpoint](R11C_ANALYTICS_AND_DIGESTS.md)

With CAREERPILOT_AGENDA=1 and CAREERPILOT_REPORTS=1, GET /api/v2/aurora includes report. GET /api/v2/aurora/reports accepts start and end (exclusive) as ISO local dates and zone as an IANA name. GET /api/v2/aurora/reports/records also requires metric and supports dimension and one-based page (30 records). The summary includes counts, cohort, applications, cutoff, coverage, simulation and private status. Unknown incoming values and undefined rates are null. Original and submission rows include linked outcomes through cutoff. Groups cover the whole metric selection. Invalid windows return 422. Disabled standalone routes return 404. All use the current member's scope. R10 runs may include review snapshots. These are local read models and supply no execution authority.

## R12A · [Local checkpoint](R12A_IDENTITY_AND_WORKSPACES.md)

Only the isolated StudentHost mounts GET /student, POST /student/signin, POST /student/open/{scope} and POST /student/logout. The fixture issuer supplies a one-use cookie. The selected workspace must be in current membership. Each switch rotates cp_local and changes the response stamp. Origin, no-store, CSP, expiry and commit checks apply.

## R12B · [Local checkpoint](R12B_WORKER_AUTHORIZATION.md)

Process-mode delivery accepts only scope, ID, revision and queue. The database resolves a ten-minute, job-specific membership reference. A browser session cannot substitute for a worker grant.

## R12C · [Local checkpoint](R12C_EVALUATION_AND_CI.md)

GET /student/live returns one boolean on the disposable host. Authenticated GET /api/v2/aurora/health adds dependency, source age and queue status. Authorized job GET returns the correlation in the body and X-Job-Correlation.

## R12D · [Local checkpoint](R12D_RELEASE_READINESS.md)

The release launcher is local-only. Sign-in uses the disposable issuer. The verified student walkthrough creates no new send, scheduling or administrative API. Restore runs against its own isolated target.

## Reviewed CSV import

In a connected workspace, POST to the Aurora path `/sources/csv` with the planning version, source, board and UTF-8 text. Required headers are company, title and application_url. Use the column guide in Companies for optional evidence. The limit is 50 rows and 65,536 bytes. Validation returns line numbers and generic errors for an invalid batch. A valid response contains errors (empty), preview, fingerprint and the normalized batch. No URL is requested. Submit that batch and fingerprint as confirm to the existing POST /sources only after review. A changed batch or revision requires another preview. Capture never verifies an employer, enables contact or infers a closure.

## Private health snapshot

GET /api/v2/aurora/health/trace checks the current workspace and revalidates the grant before returning local database and migration state, mode, broker status, source and queue counters, reporting coverage if available, alert codes and up to 20 recent job handles in descending creation order. Attempts and elapsed seconds are numeric when known. A published message is not proof of consumption. External tracing stays disabled. Backup status is unknown. A 503 represents unavailable required dependencies. Private clients must discard buffered results on logout or workspace change. This endpoint cannot resume a task or change grants.

## Negotiated assistant responses

POST /api/v2/aurora/assistant retains the original response by default. An ask with an operation ID and Accept set to application/x-ndjson may receive up to 16 delta frames and one final result frame. Each line is a separate JSON value. Only the committed turn's visible text is eligible. Larger replies above 16,384 characters stay in authenticated history. The final result is the original operation receipt. A partial response has no success semantics. The original operation ID, payload validation, authorization, cancellation and replay rules still apply. Never parse deltas as markup, plans, tool inputs or action authority. Always clear temporary text on scope changes, interruption and cancellation.
