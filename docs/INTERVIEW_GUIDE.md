# Explaining CareerPilot in an interview

## A truthful introduction

“CareerPilot is an internship campaign platform that combines public job discovery, deterministic
eligibility checks, local semantic matching, evidence-grounded preparation and guarded autonomous
recruiter outreach with an authenticated dashboard. PostgreSQL coordinates ownership, exact approvals, reservations and audit
history. Browser and Gmail execution are isolated behind explicit authorization and STOP controls.
I tested crash recovery and uncertain outcomes locally; I have not claimed a real autonomous
application or a ranking improvement that the measurements did not show.”

## Why build this when general-purpose agents exist?

Language agents can understand pages and write text, but a campaign needs durable state across
restarts and people: which package was approved, who owns the attempt, whether a timeout happened
before or after acceptance, which capacity remains reserved and what evidence supports “submitted.”
CareerPilot supplies those controls and makes uncertainty visible. It does not need access to
another agent's scheduler or private reservation ledger for future execution.

## Important engineering decisions

**FastAPI:** typed request schemas, explicit dependencies, small HTTP interfaces and testable
boundaries. Pydantic rejects malformed model/external data. Python owns business rules; n8n is
only scheduling and routing, not a second implementation of those rules.

**PostgreSQL:** uniqueness constraints prevent duplicate identities under concurrency. Row and
advisory locks serialize claims and budget reservations. An application transition and its outbox
event commit together. A poller may deliver an event twice; its event identity and fingerprint
make the consumer idempotent. SQLAlchemy models and Alembic revisions keep schema changes reviewable.

**One execution ledger:** canonical application, history, attempts, budgets and outbox tables
are reused. Local simulations and review databases are explicitly separated from production.
The active production review service binds to the existing application database; it does not
create a replacement ledger. Google Sheets is an optional coordination/reporting adapter.

**Intelligence:** an actual local MiniLM ONNX model produces 384-dimensional vectors. Cosine
similarity captures some paraphrases that literal keyword overlap misses, but it is not evidence
of a skill or work authorization. Deterministic hard conflicts win. The held-out experiment tied
the keyword comparator, and a naive weighted blend was worse, so the default blend is zero.

**Grounded generation:** the replaceable structured provider extracts quoted requirements and
selects approved fact IDs for writing. A renderer emits approved factual sentences. This limits
free-form fluency but makes unsupported candidate claims harder to introduce. Remote inference is
disabled until spending and private-data permissions are explicit. Cache identity includes model,
prompt, schema and input hashes; unresolved calls retain conservative cost reservations.

**Application state:** preparation, review, ownership, claim, attempt, evidence and response are
different concepts. A high match score does not mean “approved.” Clicking submit does not mean
“accepted.” A human-reported receipt is attributed to that person and is not labeled provider-verified.

**Leases:** a claim expires so a crashed worker cannot hold a job forever. An expired claim is
not permission to repeat an action that may already have happened. Once acceptance is uncertain,
the application and capacity stay on hold until manual evidence reconciliation.

**Reservations:** pending and uncertain attempts consume capacity, including across a day
boundary. The 30/day application policy is prospective for CareerPilot, not a claim of global
control over inaccessible historical activity. Retrospective human reports are recorded even
if they expose an overrun; the system must not erase inconvenient reality to fit a limit.

**Playwright:** controlled contexts, exact package/asset binding, preview, STOP and lease checks
before effects, bounded runtime and worker-owned process cleanup. Greenhouse/Lever/Ashby-style
mock flows are verified. A portal brand is not proof its live flow works. CAPTCHA, OTP, interviews,
personal declarations and restricted dependencies route to human assistance rather than bypass.

**External uncertainty:** exactly-once delivery over a network cannot be promised without a
provider idempotency contract. The design favors a held reservation and a missed attempt over
a duplicate application/email. Gmail acceptance is separate from downstream delivery retries
or a bounce; an accepted send remains one historical accepted send.

**Scaling:** partition work by provider/company, bound concurrency and per-host rates, move
browser workers to isolated hosts, and monitor queue latency/lease churn/error classes. Keep
the database transaction boundary small. Add vector indexes only when the present bounded local
comparisons are measured to be insufficient. Use a central secret store and per-service roles
before multi-user deployment.

## What is implemented and what remains gated

Real scheduled discovery, Gmail acceptance, bounded monitoring and follow-up operation have
operator verification. Exact-hash résumé attachments, incremental contact verification and
staged outreach safeguards are implemented. These controls do not establish a real automated
portal submission. See the public [release status](../PROGRESS.md); private operator records
and personal correspondence are intentionally excluded from this repository.

Application STOP remains active without a permitted, verified form/receipt route. No measured
remote LLM performance, global historical exclusivity, guaranteed delivery or cloud deployment
is claimed. Follow-ups remain subject to reply and delivery holds. The campaign has a fixed expiry.

## Résumé bullets and demonstration

Use the three current bullets and five-minute script in [the demo guide](DEMO.md).
They separate observed operational results from synthetic recovery tests and do not claim that
embeddings improved ranking. Keep private candidate data and mailbox evidence out of recordings.

Discuss conversation isolation, separately gated typed chat, shared verification budgets and
policy-aware follow-ups using synthetic fixtures. Describe implementation separately from
provider outcomes. See [pre-V2 checkpoint](PRE_V2_CHECKPOINT.md).
