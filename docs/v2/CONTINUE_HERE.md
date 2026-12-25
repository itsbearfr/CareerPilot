# Continue CareerPilot V2

## Checkout and progress

Work on the careerpilot-v2 branch. Read README.md, ARCHITECTURE.md, docs/SECURITY.md and docs/PRE_V2_CHECKPOINT.md first. Read docs/v2/PROGRESS.md and docs/v2/COMPLETION_STATUS.md for the latest checkpoints and limitations. The authoritative per-capability record is evaluation/capabilities_final.json. It retains all 182 IDs and their evidence history.

The comprehensive completion run started at 2faac78. A1, A2, A3, A4, the rollback and Word verification checkpoint, and the B1/B3/B4 shared-decisions, Studio-gaps and rule-compilation fixes are complete locally. The matrix (`evaluation/capabilities_final.json`) still records the verified baseline counts until each newly implemented capability ID is bound to its commit hash in a follow-up metadata update.

## Next work

All remaining unblocked local gaps in B1 (shared search decisions, contact history, route veto), B3 (Studio missing evidence) and B4 (contradictory rule compilation and explicit template prerequisites) are implemented and verified locally. Remaining work is either: (1) binding commit-hashed proof entries in `evaluation/capabilities_final.json` after this commit, (2) running a full `scripts/offline_quality.py --full` suite before any release candidate, or (3) D1–D5 external integrations requiring separate credentials, assets and authorization (real identity provider, Redis/Docker broker, isolated n8n runtime, approved model weights, Gmail/Calendar sandboxes, S3 store and live board grants).

## Verification and checkpoints

Use Python 3.11 and the locked project environment. Read scripts/offline_quality.py for supported checks. Run targeted tests after changes, then python -B scripts/offline_quality.py --quick and --full in the isolated local environment. Follow docs/v2/COMPLETION_STATUS.md for specific reproductions. Verify release hashes with scripts/build_release_candidate.py --audit-only and preserve the publication allowlist. Record exact test counts and remaining limits. Stage intended paths explicitly and make narrow local commits.

## Boundaries

Use disposable databases, synthetic records and local fixtures. Preserve existing approval, accounting, cancellation, reconciliation and rollback behavior. Do not activate providers, real messages, submissions, schedules, deployments or persistent migrations without separate authority. Keep private data, credentials, runtime artifacts and raw logs out of Git. External proof requires separate scoped authorization. The local private journal is not published; the tracked progress and capability files contain the portable handoff.
