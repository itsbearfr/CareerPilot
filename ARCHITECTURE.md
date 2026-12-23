# Architecture

CareerPilot combines a FastAPI/Python service, PostgreSQL, a Playwright worker, Gmail adapters,
n8n scheduling and a private HTML/CSS/JavaScript dashboard. It reuses one authoritative ledger
for each execution channel; a spreadsheet or model response is not an execution authority.

## Discovery and preparation

Validated source configurations choose bounded Greenhouse, Lever, Ashby and FreeHire adapters.
Adapters record provider IDs, canonical links, pagination/coverage, source timestamps and errors.
Incomplete responses, denied access and timeouts never prove vacancy closure. Source examples
are historical and must be revalidated before a live deployment.

Deterministic matching separates explicit hard conflicts from unknown employer information.
The weighted rubric covers skills, domain, education, availability/location and growth.
Package preparation uses verified facts and exact résumé hashes. Unsupported questions,
personal declarations and new consent enter a human-intervention queue.

## Execution boundaries

Campaign grants bind the candidate facts, assets, allowed actions, destinations, permissions,
limits and expiry. Internally derived package approval still binds the exact payload. Ownership,
version checks and leases prevent two participating workers from executing the same application.

```mermaid
sequenceDiagram
    participant W as Worker
    participant DB as PostgreSQL
    participant P as External provider
    W->>DB: Check grant, package, STOP, duplicates and budget
    DB-->>W: Durable reservation and expiring claim
    W->>DB: Record dispatch intent; revalidate before action
    W->>P: One authorized external attempt
    alt Confirmed provider acceptance
        P-->>W: Receipt and identifiers
        W->>DB: Reconcile evidence, budget and outbox
    else Uncertain outcome
        W->>DB: Retain capacity; manual evidence reconciliation
        Note over W,DB: Never automatically resend
    end
```

STOP prevents newly admitted actions; it cannot recall an action already accepted by a provider.
Accepted sends and downstream delivery retries are distinct. Company-level suppression,
opt-outs and uncertain-attempt holds survive restarts. Prospective local budgets do not claim
control over inaccessible external actors or erase historical uncertainty.

## Outreach and monitoring

Official contact evidence, permitted professional use, relevance and freshness are prerequisites.
An imported address is never automatic sending authority. Exact recipient, subject, body and
attachment hashes bind the approval. Gmail acceptance is verified separately from delivery.
Bounded monitoring associates replies, delivery failures and deadlines with the correct history.
Follow-ups use the original thread and stop after replies, bounces, opt-outs, expiry or uncertainty.

The latest verifier preserves six requests per batch and three per hostname. It checks the
destination robots policy before an approved apex/www redirect, defers untouched contacts when
the request budget is insufficient, and refreshes eligible stale leads without clearing holds.

## Browser and workspace

The Playwright subsystem supports local Greenhouse-, Lever- and Ashby-style fixtures, field
mapping, résumé selection, previews, controlled submission, evidence and crash recovery.
Real portal submission is parked: synthetic receipts are never real employer evidence.

The conversational workspace keeps private documents and drafts local. Production activity feeds
use read-only database access. Explicit chat send commands pass through the existing campaign
executor, shared lock and all sending checks; a general chat response cannot invoke Gmail.

## Model interfaces

MiniLM ONNX embeddings are advisory. Deterministic rules retain authority over mandatory eligibility,
permissions and transactions. Optional structured providers validate grounded outputs. Groq's public
research path excludes private CV/email/profile content and raw private questions. Local Ollama/Qwen
is an alternative with hardware constraints. Provider failure is visible and cannot trigger a paid
fallback or an external-action retry.

## Deployment

Docker assets and migration histories are included. Runtime secrets, grants, private records and
scheduled execution state are not. Backups, restore rehearsal, restricted roles, loopback authentication,
health checks and paired rollback are operator responsibilities before a production change.

## Preserved pre-V2 implementation

Conversation IDs isolate chats and retain selected-role context. Company names, saved URLs
and result ordinals resolve only to known sources; ambiguous requests ask for clarification.
Public-job explanations use question-specific prompts. CV-fit and campaign-status answers
use local evidence. Typed Groq chat requires separate consent, defaults off, and shares only
the typed question, up to four previously shared turns, and optional captured public job text.
Stored CVs, profiles, email and operational tool results remain excluded. Model output cannot
authorize or execute actions.

Explicit outreach commands accept 1–20 messages (one when unnumbered), bounded by the
installed campaign's remaining capacity. Preview does not verify or send. Empty-queue
preparation shares the hourly lock and durable verification window with scheduled work:
at most two companies, six GET requests and three requests per host per UTC clock hour.
Interruptions consume the window. Exact contact evidence, freshness, suppression, approvals,
attachment hashes, idempotency and uncertain-outcome holds remain mandatory.

Weekday-only policy remains the backward-compatible default. All-days operation requires
explicit authority in both campaign and execution policies. The amendment preserves limits,
expiry, consumption and STOP. Day 4/Day 9 follow-ups retain their maximum of two, 09:00–18:00
IST window and at most one due attempt per cycle. This source checkpoint grants no live authority.

The existing frontend retains conversation history, role discussion, safe text/list rendering,
consent labels and policy-sensitive limit labels. The PowerShell launchers read separately
provisioned private configuration; public installation contains no runtime credentials or models.

## Optional local Aurora client

The approved Phase 3A [Vue 3, Vite and TypeScript frontend](docs/v2/FRONTEND_ARCHITECTURE.md)
supersedes the proposed Next.js client. FastAPI remains the application backend.
The profiles demo can mount a compiled synthetic dashboard at /v2/ behind its
existing session. [Phase 3B](docs/v2/PHASE_3B_REPORT.md) adds a separate
default-off --aurora-connected option for local profile hosts. It exposes
projected reads and a versioned local bookmark command. Legacy interfaces,
database services, workers and execution controls remain independent of Node.js
and the client build.

## Connected V2 simulation

The [workbench data flow](docs/v2/LOCAL_WORKBENCH.md#storage-trust-and-compatibility) extends the existing authenticated Aurora router. Workbench state lives under the versioned planning record. The public capture path accepts explicit metadata and makes no network request. Draft bindings cover selected evidence and CV versions. Account-specific storage uses independent owned rows in a separately enabled adapter. No state change in this module is a submission, delivery receipt, campaign authorization or trigger for an external service.

## Local student trust boundary

The [disposable student host](docs/v2/R12A_IDENTITY_AND_WORKSPACES.md) exchanges an expiring test issuer proof for a rotating server session. Each membership is checked against the workspace database. Its ready marker must agree with its document root. A change of principal invalidates the view and cached responses. The legacy operator and manual connected host remain separate.

[Standalone jobs](docs/v2/R12B_WORKER_AUTHORIZATION.md) resolve their scope, revision and fixed lifetime from the local durable outbox. The worker receives no browser authority. Fencing at transaction commit and explicit recovery preserve existing holds. A report snapshot lasts one digest only. [Local diagnostics](docs/v2/R12C_EVALUATION_AND_CI.md) export nothing. [Recovery and rollback](docs/v2/R12D_RELEASE_READINESS.md) require database and file integrity to be checked together.

## Personal installation boundary

The single-user [personal launcher](docs/v2/PERSONAL_WORKSPACE.md) supplies an explicit member to WorkspaceHost. The purpose-marked local database and separate private documents share a namespace. A fresh-only Alembic environment reuses the five current revision directories in one transaction. No duplicate version chain or schema head was introduced. Startup verifies all heads and the ownership marker. It never adopts operator data. Local session termination revokes the host membership. The standalone and distributed worker paths remain off in this mode.
