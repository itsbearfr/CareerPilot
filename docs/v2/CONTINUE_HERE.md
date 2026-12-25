# Continue CareerPilot V2

## Checkout and progress

Work on the careerpilot-v2 branch. Read README.md, ARCHITECTURE.md, docs/SECURITY.md and docs/PRE_V2_CHECKPOINT.md first. Read docs/v2/PROGRESS.md and docs/v2/COMPLETION_STATUS.md for the latest checkpoints and limitations. The authoritative per-capability record is evaluation/capabilities_final.json. It retains all 182 IDs and their evidence history.

The comprehensive completion run started at 2faac78. A1, A2, A3, A4, the rollback and Word verification checkpoint, and the B1/B3/B4 shared-decisions, Studio-gaps and rule-compilation fixes (`7f605e88bcac8682a5b6da7676aade00270ef686`) are complete and verified by a full `scripts/offline_quality.py --full` run (`2,440` Python, `21` Vitest, `15` Playwright, `50/50` assistant, `59 passed` / `1 known_findings`, `0` external attempts). The matrix (`evaluation/capabilities_final.json`) records `97 offline_verified`, `52 partial`, `19 simulated`, `8 externally_unverified`, `4 disabled` and `2 configuration_required`.

## Next work

All directly testable local backend and workbench contracts through Wave 1 (`CP003`, `CP008`, `CP009`, `CP010`, `CP013`, `CP033`, `CP046`, `CP047`, `CP050`, `CP053`, `CP055`, `CP058`, `CP063`, `CP064`, `CP090`, `CP103`, `CP113`, `CP125`, `CP127`, `CP145`, `CP154`, `CP164`, `CP170`, `CP177`) are implemented and verified locally (`113 offline_verified` after proof binding). Remaining items are: (1) human/manual accessibility, theme, zoom, screen-reader, toolbar-gesture and clean-machine checks (`CP002`, `CP006`, `CP029`, `CP031`, `CP034`, `CP035`, `CP115`, `CP157`, `CP161`, `CP168`, `CP171`, `CP172`), (2) broader multi-step UI/lifecycle rehearsals, and (3) D1–D5 external integrations requiring separate credentials, assets, hardware or authorization.

## Verification and checkpoints

Use Python 3.11 and the locked project environment. Read scripts/offline_quality.py for supported checks. Run targeted tests after changes, then python -B scripts/offline_quality.py --quick and --full in the isolated local environment. Follow docs/v2/COMPLETION_STATUS.md for specific reproductions. Verify release hashes with scripts/build_release_candidate.py --audit-only and preserve the publication allowlist. Record exact test counts and remaining limits. Stage intended paths explicitly and make narrow local commits.

## Boundaries

Use disposable databases, synthetic records and local fixtures. Preserve existing approval, accounting, cancellation, reconciliation and rollback behavior. Do not activate providers, real messages, submissions, schedules, deployments or persistent migrations without separate authority. Keep private data, credentials, runtime artifacts and raw logs out of Git. External proof requires separate scoped authorization. The local private journal is not published; the tracked progress and capability files contain the portable handoff.
