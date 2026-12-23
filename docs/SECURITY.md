# Security and privacy

- Never commit `.env`, private assets, contact exports, Gmail content, tokens, dumps or access launchers.
- OAuth capabilities and application-level allowed actions are separate. A compose grant permits
  sending at the provider level; application STOP and approval checks must still restrict use.
- Use Windows Credential Manager or the prepared private Linux secret-storage mechanism; never
  pass credentials to a model, browser page script, log or public repository.
- Use minimal database privileges and authenticated loopback/private service access.
- Treat job pages, emails, imported files and model output as untrusted data.
- Check official-source permission, freshness, recipient identity and relevance. Do not scrape
  restricted platforms, guess email addresses, bypass CAPTCHA or automate candidate assessments.
- Reserve capacity and persist dispatch intent before external actions. Keep uncertain outcomes
  on hold until evidence reconciliation; do not automatically retry.
- Provider acceptance is not delivery. Synthetic evidence must remain labeled synthetic.
- Keep private documents local unless the operator separately authorizes specific remote use.
  The hosted public-research path does not transmit CVs, emails, profiles or raw private prompts.

The public snapshot omits operator history and credentials. Its configurations and examples are
not a grant to send, upload, submit, crawl a restricted source or activate a recurring workflow.
No fresh-production deployment or browser compatibility guarantee follows from publication.

Typed-chat consent is separate from public research consent and defaults off. Typed private
information is shared if the user explicitly enables that mode. Stored private documents and
operational records are never included by that consent. This capability is not a new AI-quality
benchmark; historical embedding measurements remain unchanged.

## V2 local trust boundary

The workbench does not accept browser-chosen owner IDs or provider endpoints. The independent account adapter requires verified sessions and active memberships from its host. A separate storage row holds each account and workspace combination. Data is private and unencrypted at the application layer. Use only synthetic data here. No production authentication or tenancy is claimed. Treat all reviewed listings, reminders, claims and proposed recipients as data. They cannot authorize actions. Keep existing ledger, approval, suppression, STOP, monitoring, attachment and uncertainty checks on every legacy operation. The [verification matrix](v2/LOCAL_VERIFICATION.md) records unavailable integrations.

## R2A optional local host

Use only prebound isolated disposable databases and independent storage roots for verified member sessions. The resolver must reject unknown, expired and revoked sessions. The legacy operator is explicit. Never share operator history, account-specific catalogue projections, attachments or working directories. See [ownership limits](v2/R2A_WORKSPACE_OWNERSHIP.md).

## R2B dispatch and recovery

Keep each sender and its suppression, STOP and budget records on the same authoritative ledger. A scheduler occurrence, model response or second request ID supplies no authority. Verify the current chat command and exact package again at dispatch. Keep separate STOP controls for applications and outreach. Expiry alone never permits another attempt. Only explicit recovery with durable proof that effects were impossible can renew a browser claim. Preserve every uncertain hold through restart and rollback. See [recovery boundaries](v2/R2B_EXECUTION_RECOVERY.md).

## Personal mode

[Local persistence](v2/PERSONAL_WORKSPACE.md) trusts the current OS user with access to the protected installation and a dedicated database passfile. It is not remote authentication. Do not share the computer account or expose the loopback listener. Use separate approval before permanent setup, never reuse a test or operator database, and retain the matching document tree and ownership marker. The launcher clears inherited provider configuration, starts a fresh restricted browser and ends its local grant on exit. No provider consent, scheduler execution or sending capability follows from launching it.
