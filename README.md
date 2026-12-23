# CareerPilot

**A private internship research and outreach assistant with durable execution controls.**

Discover opportunities, understand role requirements, compare and tailor résumé drafts,
and operate explicitly authorized recruiter outreach from a conversational workspace.
PostgreSQL keeps the authoritative history; an AI response never grants permission to act.

Python · FastAPI · PostgreSQL · SQLAlchemy · Alembic · Playwright · n8n · Docker · Gmail OAuth

[Setup](docs/SETUP.md) · [Architecture](ARCHITECTURE.md) · [Security](docs/SECURITY.md) ·
[Measured evaluation](docs/AI_EVALUATION.md) · [Demo](docs/DEMO.md) ·
[Interview guide](docs/INTERVIEW_GUIDE.md)

## What it does

| Area | Implemented capability |
| --- | --- |
| Research | Bounded Greenhouse, Lever, Ashby and permitted FreeHire adapters; stable provider IDs, freshness evidence and deduplication |
| Matching | Hard eligibility checks separated from missing information, a weighted deterministic score and advisory local embeddings |
| Workspace | Chat, searchable opportunities, versioned private CVs, PDF/DOCX drafts, campaign activity and response alerts |
| Outreach | Verified professional contacts, factual personalization, hash-bound résumé attachments, opt-outs and company-level duplicate holds |
| Follow-ups | Same-thread Day 4/Day 9 scheduling, at most two follow-ups, and cancellation after replies, bounces or uncertainty |
| Reliability | Durable reservations, expiring claims, transactional outbox, idempotency, emergency STOP and no automatic uncertain retries |
| Browser subsystem | Playwright field discovery/mapping, previews, controlled uploads, submission and confirmation paths tested against local mock portals |

**Evidence boundary:** live Gmail acceptance, monitoring and follow-up operation have been
verified in the operator environment. Gmail acceptance is not proof of delivery. No successful
real autonomous employer-portal submission is claimed; that channel remains parked/STOPped.
The public checkout contains source and synthetic fixtures, not an active campaign or credentials.

## Workflow

```mermaid
flowchart LR
    Sources[Permitted public sources] --> Discovery[Normalize and deduplicate]
    Discovery --> Match[Eligibility and ranking]
    Match --> Prepare[Verified facts and résumé package]
    Prepare --> Authority[Campaign scope and personal exceptions]
    Authority --> Ledger[(PostgreSQL ledger)]
    Ledger --> Outreach[Guarded Gmail executor]
    Ledger --> Browser[Playwright worker: live channel parked]
    Outreach --> Monitor[Replies, bounces and deadlines]
    Monitor --> Ledger
    Ledger --> UI[Private conversational workspace]
    Scheduler[n8n hourly trigger] --> Discovery
```

## Intelligence and privacy

- A deterministic baseline enforces eligibility and factual constraints.
- Local MiniLM ONNX embeddings are advisory: the small evaluation did **not** show a ranking gain.
- Optional Groq answers use captured **public job descriptions**. CVs, email contents, candidate
  profiles and raw private questions are excluded from that hosted-model path.
- A local Qwen3 4B/Ollama provider is implemented for suitable hardware; private-document
  deterministic fallback remains available. No model assets or keys are distributed.
- Generated résumé versions are review drafts; they never silently replace an approved attachment.

## Quick start

Use Python 3.11, uv and Docker in a **fresh local environment**. The safe demonstration uses
fictional data and a disposable database; it does not send emails or submit applications.

```powershell
uv sync --frozen --extra assistant --extra intelligence --cache-dir private/cache/uv
.venv\Scripts\python.exe scripts/init_env.py
docker compose up -d postgres --wait
.venv\Scripts\python.exe scripts/local_mvp.py --initialize-disposable
.venv\Scripts\python.exe scripts/local_mvp.py --serve --port 8013
```

Open the generated `private/mvp-8013/OPEN_DASHBOARD.html`. Keep it private. See
[setup](docs/SETUP.md) before configuring any real account or live execution.

## Verification

See [pre-V2 checkpoint](docs/PRE_V2_CHECKPOINT.md) for current preservation validation.
Historical suite results are not current test results or production activation evidence.

Measured held-out NDCG@3: keyword comparator **0.8935**, local embeddings **0.8935**,
80/20 keyword/semantic blend **0.8395**. The benchmark is small and author-labeled;
see [evaluation methodology](docs/AI_EVALUATION.md).

## Repository map

- `backend/app/`: APIs, matching, browser worker, campaign and outreach controls, workspace.
- `backend/tests/`: synthetic unit, browser and disposable-PostgreSQL tests.
- `scripts/`: local setup, verification, controlled operator tools and release checks.
- `config/`: fixture/default configurations and historical public-source inspection examples.
- `workflows/`: n8n workflow definitions; importing does not authorize activation.
- `evaluation/`: retained synthetic intelligence cases.

Private profiles, résumés, recruiter exports, Gmail messages, OAuth tokens, database credentials,
backups, runtime configuration and operator logs are excluded. Historical employer examples
are not promises of current vacancies or permission to automate those sites.

## Limits

Local scheduling requires the laptop and services to be running. Hosted operation is a separate
deployment decision. Source restrictions, authentication, CAPTCHA, assessments, unknown personal
facts and materially new consent are never bypassed. No delivery, recruiter-response rate or
AI accuracy improvement is claimed without corresponding evidence.

This public snapshot contains no campaign authorization. All real external actions require
the operator's own credentials, current permissions, explicit scope and safety checks.
No software license has been selected; third-party components retain their own licenses.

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

## V2 connected workbench

The [local guide](docs/v2/LOCAL_WORKBENCH.md) covers the disposable launcher, synthetic data, reviewed imports, ranking, draft review, résumé exports, inactive rule simulations, practice and optional components. Read the [verification matrix](docs/v2/LOCAL_VERIFICATION.md) before evaluating coverage. These paths are isolated from the existing operator workflow.

## Disposable student demo

See the [R12 local runbook](docs/v2/R12D_RELEASE_READINESS.md) for prerequisites and limitations. After setup, run `.\.venv\Scripts\python.exe -B scripts\rehearse_student.py --demo --seconds 300` from PowerShell. Sign in through the local fixture and choose Study 1. Close its tab to discard this session. Use `scripts/offline_quality.py --quick` or `--full` with the same interpreter for synthetic checks. No personal account or provider configuration is needed.

## Personal Aurora

For an opt-in local workspace that retains its records, see [personal setup and recovery](docs/v2/PERSONAL_WORKSPACE.md). The disposable student walkthrough remains separate. No original account, hosted service or schedule is enabled by this path.
