# Phase 3 plan

The approved Phase 3A architecture replaces the Next.js proposal with Vue 3,
Vite, strict TypeScript, Vue Router, Tailwind CSS and shadcn-vue. Pinia owns
transient interface state. TanStack Vue Query owns reads. Lucide Vue and
Motion Vue support icons and restrained transitions. FastAPI remains the
only application backend. See [frontend architecture](FRONTEND_ARCHITECTURE.md).

1. Phase 3A establishes an opt-in local Aurora shell and dashboard with accessible
   navigation and mobile layouts. The compiled client is available on the authenticated
   simulation host. Its data is wholly synthetic. Cookie, origin, CSP, expiry, no-store,
   legacy routes and private bootstrap rules stay in place.

[Phase 3B](PHASE_3B_REPORT.md) connects Overview, Discover, Saved, Calendar
and assisted records on opt-in local profile hosts, with handoffs for editing
and the assistant. The broader scope below remains prospective. Preserve the
local profile flag, compatibility APIs, legacy navigation, assistant context,
authorization and all receipt and hold rules.

2. Deliver Home, Discover, Applications, profile and settings first. Use the new
   typed profile API for onboarding, history and editing. Display the actual
   source time, missing evidence, profile revision and pending proposals.
3. Build list and board tracking on existing application commands and history.
   Preserve exact package and résumé hashes. Opening an employer link or sending
   an enquiry provides no evidence of submission. Reject unsupported transitions.
4. Maintain assistant, outreach, company, CV, calendar and other existing workflows.
   Introduce other destinations only with working data and explicit phase authority.
   No new ranking algorithm, GitHub ingestion, automation activation or production
   data conversion follows from a frontend migration.
5. Recheck complete test identities, migration disable/re-enable, concurrency,
   accessible keyboard and focus behavior, layout, privacy boundaries and
   [repeatable benchmark workloads](PHASE_2_PERFORMANCE.md). Profile history
   pagination, smaller overview payloads and slower browser tails remain open.
   Require a local rollback and an independent verified checkpoint.
