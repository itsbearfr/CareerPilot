# Continue CareerPilot V2

## Checkout and progress

Work on the careerpilot-v2 branch. Read README.md, ARCHITECTURE.md, docs/SECURITY.md and docs/PRE_V2_CHECKPOINT.md first. Read docs/v2/PROGRESS.md and docs/v2/COMPLETION_STATUS.md for the latest checkpoints and limitations. The authoritative per-capability record is evaluation/capabilities_final.json. It retains all 182 IDs and their evidence history.

Start with the [integration results](LOCAL_INTEGRATIONS.md) for MiniLM, GitHub evidence, Gmail controls and independent worker delivery at `6c37804`. The targeted run passed 738 tests without live transports. The [earlier local checks](LOCAL_ACCEPTANCE.md) cover reader performance, recovery, Windows installation and known limitations. Revision `8771d80` passed 2,479 Python, 21 Vitest, 15 Playwright and 50 synthetic assistant cases in the full run. Eight historical formatting findings remain. The subsequent desktop changes have separate targeted verification.

## Next work

The [personal workspace](PERSONAL_WORKSPACE.md) starts on demand from the Windows Start menu. Keep development and tests isolated from a running installation. Use disposable targets only. Never include personal databases, documents, exports, passfiles, backups or browser sessions in Git.

The register records 139 offline verifications. Of the 43 remaining rows, 11 are partial, 19 simulated, eight externally unverified, four disabled and one requires configuration. CP035 needs screen-reader validation, CP149 needs independent temporal labels and CP171 needs an agreed performance target. See each row for the exact test or approval required. Live systems remain off.

## Verification and checkpoints

Use Python 3.11 and the locked project environment. Read scripts/offline_quality.py for supported checks. Run targeted tests after changes, then python -B scripts/offline_quality.py --quick and --full in the isolated local environment. Follow docs/v2/COMPLETION_STATUS.md for specific reproductions. Verify release hashes with scripts/build_release_candidate.py --audit-only and preserve the publication allowlist. Record exact test counts and remaining limits. Stage intended paths explicitly and make narrow local commits.

## Boundaries

Use disposable databases, synthetic records and local fixtures. Preserve existing approval, accounting, cancellation, reconciliation and rollback behavior. Do not activate providers, real messages, submissions, schedules, deployments or persistent migrations without separate authority. Keep private data, credentials, runtime artifacts and raw logs out of Git. External proof requires separate scoped authorization. The local private journal is not published; the tracked progress and capability files contain the portable handoff.
