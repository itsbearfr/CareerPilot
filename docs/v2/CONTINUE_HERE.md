# Continue CareerPilot V2

## Checkout and progress

Work on the careerpilot-v2 branch. Read README.md, ARCHITECTURE.md, docs/SECURITY.md and docs/PRE_V2_CHECKPOINT.md first. Read docs/v2/PROGRESS.md and docs/v2/COMPLETION_STATUS.md for the latest checkpoints and limitations. The authoritative per-capability record is evaluation/capabilities_final.json. It retains all 182 IDs and their evidence history.

The comprehensive completion run started at 2faac78. A1, A2, A3, A4 and the rollback and Word verification checkpoint are committed. The last implementation checkpoint before this handoff is a7389f7. The matrix records 89 offline verified, 60 partial, 19 simulated, 8 externally unverified, 4 disabled and 2 requiring configuration. These are distinct states and do not imply live integrations.

## Next work

Start B1 with shared search decisions, company contact history and route restrictions across Discover, assistant, saved searches and automation. Continue B2 personal workspace and Aurora, B3 assistant and Studio, B4 workflow templates and reporting, B5 reproducibility and performance, C1 profiles and sources, C2 optional tools and learning, then D1 through D5 prerequisites and disabled capabilities. Follow the acceptance and next_test fields per ID. Keep external prerequisites explicit. The original comprehensive brief and raw audit files were supplied locally and remain outside the published release.

## Verification and checkpoints

Use Python 3.11 and the locked project environment. Read scripts/offline_quality.py for supported checks. Run targeted tests after changes, then python -B scripts/offline_quality.py --quick and --full in the isolated local environment. Follow docs/v2/COMPLETION_STATUS.md for specific reproductions. Verify release hashes with scripts/build_release_candidate.py --audit-only and preserve the publication allowlist. Record exact test counts and remaining limits. Stage intended paths explicitly and make narrow local commits.

## Boundaries

Use disposable databases, synthetic records and local fixtures. Preserve existing approval, accounting, cancellation, reconciliation and rollback behavior. Do not activate providers, real messages, submissions, schedules, deployments or persistent migrations without separate authority. Keep private data, credentials, runtime artifacts and raw logs out of Git. External proof requires separate scoped authorization. The local private journal is not published; the tracked progress and capability files contain the portable handoff.
