# Development conventions

Read README.md, ARCHITECTURE.md and docs/SECURITY.md before changing execution behavior.
Use Python 3.11, locked dependencies, Ruff, targeted pytest and isolated disposable databases.
Keep private data and secrets out of code, fixtures, screenshots, logs and Git history.
Never infer permission for real external actions from examples, tests or repository access.
Reuse existing ledgers, approvals, budget reservations, leases, STOP and outbox mechanisms.
Unknown outcomes must remain held; no automatic uncertain resend or invented submission evidence.
Keep models advisory and validate factual output against approved evidence. Do not transmit
private CVs, emails, profiles or raw private prompts through the public research provider.
Do not apply persistent migrations, restart deployed services or activate schedules without authority.
Distinguish synthetic tests from real provider outcomes and targeted counts from full-suite results.
