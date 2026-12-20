# R1 correctness report

Local R1 on branch `careerpilot-v2`. Parent `e41079c6d2ff59c9c3bb875d450c50fdf44d938e`. The checkpoint is identified by the subject `fix: enforce eligibility and search rules, resolve CV context and reconcile draft reviews`. The branch and audited revision matched. The index was empty. The 18 prior audit files were untracked. Their paths and SHA-256 digests were recorded before edits and checked again before staging. They remain outside the publication allowlist and commit.

## Evidence and scope

The initial collection reproduced the audited 1,897 Python, 11 Vitest and 15 Playwright identities. Before runtime edits, the first 21 new tests gave 19 failing assertions and two passing controls. These are parameterized cases across five defects. No fixture or test setup exceptions occurred in that baseline. Later controls bring R1 to 27 Python cases. The synthetic connected journey was also extended in `scripts/workbench_smoke.py::r1_journey`.

All backend symbols below are relative to `backend/app/`. Test IDs refer to `backend/tests/test_r1_correctness.py`. Nothing in the fixes confers execution authority.

## 1. Work authorization

**Root cause.** The third entry of the public V2 baseline catalogue contains a nested work_authorization failure on summer_2027 with alignment 99. `matching/application_policy.py::assess` and `opportunities/projections.py::project_catalog` recognize it. `workbench/ranking.py::rank` previously tested only a top-level eligibility string. Active Aurora and profile search did not consistently apply that veto.

**Before.** The controlled high-score listing was an extra match in both keyword and BM25. The unmodified audited Spec returned one match, zero reviews and zero exclusions. In the later profile control, active search returned two keys where one was admissible.

**Change and result.** `opportunities/search.py::recommendation_conflicts` reads the applicable track and uses existing policy assessment, projected hard conflicts and explicit ineligibility. Ranking, rules, active dashboard and profile searches, and scoped conversational fallback use that admission boundary. The independent replay returned zero matches, one exclusion and the reason work_authorization. Compatible and unconfirmed controls remain available with their evidence status. Missing requirements do not become proof of eligibility. A saved listing and a deliberate ineligible filter retain access to the evidence.

**Tests.** `test_authorization_veto[keyword]`, `test_authorization_veto[bm25]`, `test_connected_conflict_and_saved_history`, `test_profile_matches_respect_conflict` and `test_veto_is_track_specific`. The first implementation over-filtered a frozen legacy chat fixture with a second compatible track. The original compatibility assertion exposed that difference. Legacy unscoped chat keeps its aggregate, best-compatible-track interpretation. An explicit track cannot borrow another track's eligibility. No campaign or submission policy changed.

## 2. Unpaid roles

**Root cause.** The typed unpaid setting survived parsing and storage, but rank invoked `profiles/search.py::compensation` only for paid_only or a specified minimum. Thus exclude alone did nothing.

**Before.** The audited request used `Spec(unpaid="exclude")` with an unpaid label and an empty compensation object. Its expected empty matches list contained the unpaid record. The paid_only control excluded it. The saved-filter replay also returned the unpaid key.

**Change and result.** Standalone exclusion now calls the same compensation predicate. The stipend label is case and whitespace normalized. An explicit unpaid label or a finite zero amount takes precedence over contradictory paid evidence. Positive pay without conflicting evidence remains eligible for this filter. Missing pay follows unknown_pay when this filter is applied. With no compensation constraint, existing default behaviour is retained. The profile preference and personalised search forms expose the unpaid control. The independent replay produced zero matches, one exclusion and Pay unpaid.

**Tests.** `test_unpaid_only`, nine `test_pay_evidence` variants and `test_saved_pay_filters`. Checked omitted and false flags, toggling inclusion, named-search restore and profile preference reload. This repair does not infer currency or normalize incomparable pay periods.

## 3. Search parity

**Root cause.** `workbench/planner.py::interpret` recognized remote but dropped the skill from “Find remote Python internships”. The skill filter on Discover also used substring matching over a different text projection.

**Before.** The assertion expected Study Lab 1 and Study Lab 3. The assistant returned three listings. Study Lab 2, whose only required skill was R, was the extra identity. A Pythonista control also exposed substring confusion.

**Change and result.** `opportunities/search.py::explicit_terms, listing_text, listing_contains, work_mode` centralize term recognition, token boundaries and listing evidence. The planner populates Spec.required, and `dashboard/aurora_discovery.py::filter_rows` uses the same listing-term test. Explicit mode searches in legacy chat and fallback apply those constraints before pagination. `workbench/ranking.py::rank` separates hard exclusions before retrieval, tie-breaking and per-bucket limits. A rejected job cannot distort BM25 frequencies. Excluded rows keep reasons and have no retrieval contribution. `workbench/rules.py::simulate` uses the same ranker.

The original three-row catalogue produced exactly the Python backend and Python ML roles in the structured and conversational results. Both excluded the R-only listing. With extra controls the remote Python plus R role was included and the on-site Python job was absent. The connected skill and mode filters and inactive rule preview agreed. The browser checked the two returned companies and opened the backend listing.

**Tests.** `test_remote_python_parity[False]`, `test_remote_python_parity[True]`, `test_constraints_before_limits`, `test_skill_parser_and_rule_compilation`. The parser has a bounded technical vocabulary. Unqualified legacy chat remains a lexical browse. The comparison concerns equivalent explicit constraints and does not require identical ordering, pagination, or interpretation of arbitrary language.

## 4. Contextual CV requests

**Root cause.** `dashboard/aurora_assistant.py::read_answer` resolved a role, but `workbench/planner.py::resolve` only reached the Studio preview for ordinal requests. Direct preparation fell through to the fit explanation.

**Before.** Instead of the expected CV preview for Study Lab 1, the response began “I compared the saved job description with your approved information locally.” Requesting the first and second roles together could silently select the first.

**Change and result.** Explicit preparation intent now uses the same preview and confirmed facts as the ordinal path. The client supplies the current role key. A removed context stays cleared. Missing or ambiguous selection prompts for a single target. Removed, stale or closed roles cannot proceed, and a changed fingerprint from the preceding selection requests review. A missing object still uses the existing conflict response. The audit replay now returns a CV preview for Study Lab 1 and directs the user to select evidence for export. A real fit question still returns an explanation. The controlled proposal case returned only the confirmed Python line. SQL was unconfirmed and was absent. Profile state was unchanged.

**Tests.** `test_selected_cv`, `test_cv_selection_boundaries`, `test_context_change_does_not_reuse_unverified_claims`, `test_ambiguous_cv_ordinals`. Separate threads, a changed catalogue, explicit switching, the original ordinal request, unconfirmed facts and a blocked send were checked. This is a local Studio handoff. No attachment replacement, provider request, inferred qualification or submission.

## 5. Pending reviews

**Root cause.** `dashboard/aurora_data.py::activity` counted legacy writing records. The desk stored items in workbench.drafts and displayed the entire collection length, including paused items. The divergence persisted after fresh reads. It was independent of timezone, pagination and cache freshness.

**Before.** A successful keep produced one desk review. The assertion on the dashboard draft count failed with `0 == 1`. Home showed zero draft reviews and one outstanding approval.

**Change and result.** `workbench/drafts.py::pending_reviews` selects review status and deduplicates by draft key. Both GET desk (additive activeReviews) and the dashboard read it. Paused items remain inspectable. Legacy and desk identities are namespaced. The dashboard includes both sources. The desk count is scoped to desk reviews. Approvals and confirmations remain distinct. Today's schedule is a separate timezone-aware metric. `aurora_home.py::home` and LocalRecords.vue route desk reviews to the desk. Existing revision invalidation refreshes the views after keep and pause.

The replay showed one approval plus one draft for two outstanding actions. After pause, the approval remained and the draft count returned to zero. Connected Chromium verified the visible count and navigation. No count is derived from visible page length.

**Tests.** `test_desk_review_totals`, `test_reviews_are_pending_across_midnight`, `test_review_and_approval_are_distinct`. Covers zero through five active items, repeat saves, duplicate legacy and desk identities, paused and terminal records, another planning row, and a local midnight in Kolkata. The operator view excludes the foreign row. Workspace ownership still needs a separate review.

## Verification

All checks were local on Windows with Python 3.11.8, PostgreSQL 17.12, Node 24.14.1 and the installed locked dependencies. The disposable database runner used the repository baseline checks with separate loopback port and evidence directory. It verified the test database, owner, cluster and disposable marker before migrating only the temporary cluster. No operational input was used.

| Check | Observed outcome |
| --- | --- |
| Full `backend/tests` via the baseline pytest runner, after the last runtime edit | 1,924 passed in 699.67 s, zero failures, errors or skips and one warning. All 1,897 baseline identities retained, plus exactly 27 R1 cases. Collection and JUnit results checked. The disjoint pytest groups were 1,508 without either marker, 205 integration-only, 53 browser-only and 158 with both markers. |
| Focused `backend/tests/test_r1_correctness.py` | 27 passed in 10.19 s. These are included in the full run. |
| Independent reruns of the original audit probes | Both vetoes excluded with reasons, two identical search results by identity, contextual CV preview, one pending draft in both views and zero after pause. |
| Frontend `npm run test` and `npm run test:e2e` | 11 Vitest tests and 15 Playwright scenarios passed with the same identities as before. Playwright took 32.5 s, including axe and layout checks at 1440 and 390 pixels. Compared Vitest suite names after normalizing the reporter separator. |
| Connected smoke via `python scripts/workbench_demo.py --smoke` and again with `--referrals` | Both passed separately with synthetic records, loopback Chromium, FastAPI and disposable PostgreSQL. Browser requests were restricted to the local server. Demo fixtures and mocked frontend tests were separate from connected verification. |
| Static checks and build | Ruff 0.17.6 lint over backend and scripts, Ruff format check on all 14 changed Python files, the Node checks in `workspace_language.cjs` and `capture.mjs`, frontend lint, Prettier, Vue typecheck and production build passed. The build took 2.14 s. |

Intermediate runs overlap. The compatibility run first had one failure and 39 passes. The corrected work-authorization group passed 97. The compensation, parity, CV and review groups passed 44, 128, 55 and 61 respectively. An intermediate import error during the ranking edit stopped one collection before execution. It was corrected before the parity rerun and was excluded from defect evidence. Two further failing assertions for profile filtering and ambiguous ordinals were repaired before the final runs. No baseline assertions were removed, skipped or relaxed. The Starlette TestClient warning about httpx remains. No dependencies were changed.

The allowlist adds only the R1 test module and this report. The manifest covers 588 reviewed files, with SHA-256 changes confined to R1. Checkpoint gates include the release script in `--audit-only` mode, staged whitespace and path review, and rechecking the 18 original audit digests. The version argument only labels the private audit output. No archive, tag, external publication or raw test artifacts are part of R1.

## Operational limits and rollback

No external system, persistent migration, schedule, deployment, new dependency, credential provisioning or permission change. The tests used disposable credentials and local fakes. STOP, consent, grants, exact approval, budgets, leases, locks, outbox, uncertain holds and submission evidence remain under their existing owners. No data rewrite or feature flag was needed. For rollback, restore this checkpoint's parent code and rebuild Aurora together. The changes require no schema downgrade. Existing records should be retained. Separate workspace ownership and competing-trigger recovery work remains open and was not started.
