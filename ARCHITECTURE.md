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
