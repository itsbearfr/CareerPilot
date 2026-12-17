# Public project specification

CareerPilot supports source-permitted internship discovery, deterministic eligibility and ranking,
verified-fact package preparation, private CV versioning, authorized recruiter outreach, scoped
Gmail monitoring and durable operational history. A conversational dashboard makes those records
accessible without giving a model direct execution authority.

The browser subsystem implements guarded local submission workflows; real portal execution is
parked and requires explicit destination compatibility, permissions and operator authorization.
Unknown information must not become an invented fact or confirmed ineligibility. Candidate consent,
interviews, assessments and consequential personal decisions remain human responsibilities.

Campaign grants configure roles, facts, assets, availability, locations, destinations, allowed
actions, limits and expiry. Limits are ceilings, not quotas. PostgreSQL is authoritative for claims,
attempts, budget reservations, approvals, evidence and outbox history. Uncertain outcomes retain
capacity and prohibit automatic retries. Separate STOP controls guard application and outreach.

No original candidate profile, private campaign instructions or operator permissions are included.
See [architecture](ARCHITECTURE.md), [setup](docs/SETUP.md) and [security](docs/SECURITY.md).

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
