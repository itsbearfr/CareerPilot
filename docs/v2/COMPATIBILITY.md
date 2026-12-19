# Compatibility contract

## Phase 1 additions

The Phase 0 reference below is historical. Phase 1 preserves legacy `jobs`, `key`,
`relevant`, `project`, `evaluation_key`, `LiveCatalog`, `PlanningState`, `ProductBase`,
`initialize` and `state` imports through adapters/re-exports. Shared planning persistence
keeps the exact metadata/table/lock/defaults. Existing API envelopes, keys, package hashes,
source tuples, cache hashes, migrations and execution controls remain unchanged.

One authenticated read-only route is additive: `POST /api/product/opportunities/query`.
Legacy clients continue using their existing routes; the three browser Discover views use
this typed query to preserve their captured filter/order behavior. No new runtime flag,
mandatory dependency or `/api/v2` interface is needed for the validated internal extraction.
No opt-in external capability is activated. UI design, selectors and controls are retained.

Canonical `opportunity:v1:` identities are internal/additive; they are never substituted
into old payloads, saved keys, package hashes or stored records. Provider identities remain
separate across sources and fixture/production/unknown classification. URL normalization
is an alias, not permission to merge rows. Ambiguous references return all candidates.

Read queries can request an expected planning version. The browser reloads the complete
snapshot once on a stale read and repeats only that query; existing mutation preconditions
and no-uncertain-external-retry rules remain intact. Query response ordering remains stable.
Workspace initialization synchronizes alerts before reading the full product snapshot so
its first search uses the resulting version. Later concurrent changes still use the guard.

Rollback: revert the Phase 1 commit as one unit, including paired UI/helper assets and
allowlist/manifest. There are no migrations, flags or user-data transformations to undo.
Existing saved roles, histories, grants, holds and document hashes remain readable by Phase 0.

Reference: `d1ea084b6347c0fa12b77b518a29bb863c726258`, Phase 0 LOCAL.
No runtime files, existing assertions, dependency locks, migrations, grants, policy
defaults or routes were changed. New fixtures and characterization are synthetic.

## Required preservation

| Surface | Contract to preserve | Evidence / regression anchor |
| --- | --- | --- |
| Discovery identity | provider/board/external ID/fixture tuple; original observation time; supplemental run evidence | `models.Job`, `repositories.jobs`; `test_postgres`, `test_discovery_expansion_postgres` |
| Product identity | digest of case-folded company + application URL; retain saved/dismissed/package references | `dashboard.product.key`; `test_product_dashboard`, `test_v2_baseline` |
| Assistant identity | raw job URL/context ID, conversation ID and result snapshot/ordinal resolution | `assistant.conversation`; `test_conversation_context`, `test_workspace_live_catalog` |
| Search differences | product retains non-intern/closed rows; chat filters, caps at eight and labels 24-hour freshness; API paginates provider rows | `test_v2_baseline`; do not force all callers to return the same list silently |
| Matching | strict reviewed API uses eligible/uncertain/ineligible; application policy uses potentially_eligible; missing facts are not conflicts | `test_matching`, `test_application_policy_v2`, `test_investigation` |
| Tracks | `summer_2027`, `six_month_remote`; keep historical fixture `summer` where used | discovery projector, product host and matching schemas |
| Application lifecycle | existing statuses, actor/owner, event ID, version, package/approval hash, claim lease and receipt | `test_application_domain`, `test_application_postgres`, `test_browser_worker` |
| Application versus enquiry | outreach without a vacancy is not a submitted application; manual handoffs preserve evidence class | `applications.assisted`, `outreach.execution_ledger`, `test_final_integration` |
| Budgets | shared authoritative reservations; limits are ceilings; holds survive expiry/restart; IST daily accounting | `test_campaign_budgets`, `test_campaign_renewal`, `test_outreach_stages` |
| STOP | separate application/outreach controls and epochs; block new actions without erasing accepted evidence | `test_campaign_execution`, `test_controlled_outreach_executor` |
| Uncertainty | committed intent without proof remains held; no retry or invented receipt; reconciliation consumes existing identity | `test_browser_submission`, `test_controlled_outreach_executor`, `test_workspace_chat_actions` |
| Contacts | approved official evidence, relevance, freshness, redirects/robots, company duplicate and opt-out holds | `test_incremental_contacts`, `test_campaign_contact_discovery`, `test_campaign_monitoring_contacts` |
| Shared verification | one durable UTC-hour batch, two companies/six GETs/three per host; interruptions consume window | `test_workspace_chat_actions`, `test_outreach_every_day` |
| Follow-ups | original thread, Day 4/9, maximum two, 09–18 IST, one due per cycle, current monitoring; preserve both operating-day paths | `test_campaign_followups`, `test_outreach_every_day` |
| Typed chat | separate default-off consent; at most four shared turns; private stored material excluded | `test_workspace_chat_actions`, `test_conversation_context` |
| Public research | no private CV/profile/email/raw private question in public provider; public captured job evidence only | `assistant.conversation.public_payload`; sentinel tests |
| Résumés | hash-bound originals, approved base and version history; generated PDF/DOCX remains a draft | `test_assistant_workspace`, `test_campaign_attachments` |
| Schemas | public 0005, browser_0002, outreach_0002, pilot_0001; keep independent version tables and guarded downgrades | `test_v2_baseline`, existing DB/migration tests |
| Legacy SQL bundle | exact reviewed 0004 + app_exec_0001 hashes and NOLOGIN/STOP defaults | `config/application_ledger/manifest.json`, `test_operational_readiness` |
| Release | explicit allowlist; linked Markdown cannot widen it; original baseline manifest immutable | `test_portfolio_release`; no private/generated operational artifacts |

## Hosts, auth and UI

The four launch modes are mapped in [current architecture](CURRENT_ARCHITECTURE.md).
Keep `--initialize-disposable`, `--serve`, `--production-review`, `--campaign-config`,
`--assistant-workspace` and the permitted 8011–8020 port range. Keep the default product
port 8013, research port 8016, controlled-host convention 8015 and discovery port 8000.
The PowerShell launchers consume separately provisioned private configuration; they
are not clean demo bootstraps.

Preserve `/`, `/developer`, `/static`, existing product/workspace assets and compatibility
routers. Login uses a fragment bootstrap and POST `/login`, rotates an HttpOnly,
SameSite=Strict `cp_local` cookie, and expires after 43,200 seconds. Host must exactly
match `127.0.0.1:<port>`; mutation Origin must equal that origin. Method/body limits,
CSP, no-store, nosniff, no-referrer and sanitized errors remain. Session renewal through
the private bootstrap must still work. Production review rejects synthetic routes.
The campaign key only authorizes the existing cycle endpoint at the HTTP boundary;
derived workspace keys only cover preview/request/prepare. Neither replaces domain grants.

JavaScript rendering tests establish text escaping and labels, not layout. The retained
Playwright tests establish only their specific synthetic journeys/viewport assertions.
Keep conversation history, safe lists, role context, consent labels and policy-sensitive
limit labels across future UI work.

## Configuration and serialized forms

Preserve environment names in `core.config.Settings`, `.env.example`, Compose files and
launchers: `DATABASE_URL`, `TEST_DATABASE_URL`, `DISCOVERY_API_KEY`, `SOURCE_CONFIG`,
`DRY_RUN`, `TIMEZONE`, `BROWSER_TEST_DATABASE_URL`, `OUTREACH_DATABASE_URL`,
`PILOT_DATABASE_URL`, `PLAYWRIGHT_BROWSERS_PATH`, `CAREERPILOT_APPLICATION_DATABASE_URL`,
`CAREERPILOT_SERVER_VAULT_DIR`, `CAREERPILOT_SERVER_VAULT_KEY_FILE` and existing n8n
endpoint/origin variables. Existing model consent/budget/provider fields are independent.
No new runtime V2 flag exists in Phase 0.

Preserve strict Pydantic request fields, JSON snapshots, source configuration versions,
campaign manifests, package hashes, MIME hashes, ledger history, Sheets event/version
envelopes and n8n inputs. See [API and workflow contracts](API_CONTRACTS.md).

## Rollback

Phase 0 changes documentation, synthetic tests and opt-in verification scripts only.
Revert its local commit to remove the additions; there are no persistent migrations or
runtime flags to roll back. Stop/remove only the named Phase 0 disposable container.
Keep generated evidence under ignored `private/phase0`; do not restore operational
databases from these fixtures. The original workspace, baseline source bytes and historic
release manifest remain unchanged. Any future Phase 1 rollback must retain legacy callers
and cannot regenerate IDs or discard newly written user state.

## Phase 2 boundary

Default-off startup does not load the candidate schema or expose V2 endpoints.
Either existing dashboard layout can opt in on a local simulation. Machine keys,
campaign runtimes and production review cannot enable profile APIs. The four old
heads, public 0005 requirement, legacy planning JSON, profile projection, application
history, campaign identity, track aliases and verified attachment hashes remain in
their existing formats. Disabling the flag retains both sets of records. See the
[migration guide](MIGRATION_GUIDE.md) for rollback and divergence handling.

The opt-in personal search and unscoped local opportunity chat apply current
preference filters. Saved and dismissed identities and shared sort order are
unchanged. Legacy Discover remains separately available. No change to selected
conversation context, typed sharing consent, contact verification windows, operating
days, STOP, budgets, uncertain outcomes or the outbox. Published API response
fields are preserved. Portal route data is fresh on each new projection.

## Local Aurora after Phase 3H

The existing Vue stack, lockfiles, FastAPI host, authentication and database histories are unchanged in ownership. No new dependency, migration branch, daemon or provider. The opt-in mount still requires the local simulation environment and profile service. An old snapshot without localAssistant keeps the link to the original assistant. Original conversation records remain readable and cannot be deleted through the new conversation controls. STOP and reconciliation states remain authoritative.

Acceptance exercised both / and /v2/ on one disposable host. The Python identity comparison retained the full prior 1,866 cases. This includes original opportunity identities and provider aliases, both policy paths, verification windows, explicit typed-chat consent, campaign approval and execution safeguards, reservations, leases, outbox and unknown-result handling. Results are from controlled tests only. Rollback instructions and setup are in [the local guide](FRONTEND_USER_GUIDE.md).
