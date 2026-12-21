"""Campaign-derived exact MIME permissions, reusing the existing Gmail executor.

No new transport and no implicit cutover. Unknown legacy capacity/STOP/opt-outs retain
their existing force. Production installation is a separate operator-approved action.
"""

from datetime import timedelta

from app.applications.domain import digest
from app.campaigns.authorization import render_answer, require
from app.campaigns.store import authority
from app.outreach.execution_domain import IST, SendApproval, mime, sha


def read_authority(session, budget_id, now, expected=None, authority_sessions=None):
    if authority_sessions is None:
        return authority(session, budget_id, "outreach", now, expected)
    # Existing application DB is authoritative; outreach operations stay in their own
    # existing ledger. No grant copy or shadow reservation system.
    with authority_sessions.begin() as canonical:
        return authority(canonical, budget_id, "outreach", now, expected)


def permission(
    session,
    budget_id,
    package,
    operation_id,
    *,
    contact_evidence,
    now,
    authority_sessions=None,
    recipes=None,
    assets=None,
):
    from app.outreach.execution_ledger import accounting, control, lock

    # Same order as reservation and dispatch, including in a single-database host.
    lock(session)

    manifest, fence = read_authority(session, budget_id, now, authority_sessions=authority_sessions)
    require(
        manifest.outreach_account_sha256 == digest(package.account.casefold()),
        "outreach_account_outside_campaign",
    )
    require(
        digest(contact_evidence) in manifest.verified_contact_hashes
        or (
            contact_evidence.get("source_evidence_sha256")
            and digest(
                {
                    k: contact_evidence.get(k)
                    for k in (
                        "recipient",
                        "company_domain",
                        "professional",
                        "source_evidence_sha256",
                    )
                }
            )
            in manifest.verified_contact_hashes
        ),
        "professional_contact_unverified",
    )
    require(
        contact_evidence.get("recipient") == package.recipient
        and contact_evidence.get("company_domain") == package.company_domain
        and contact_evidence.get("professional") is True
        and contact_evidence.get("opt_out") is False,
        "contact_clearance_mismatch",
    )
    from datetime import datetime

    checked = datetime.fromisoformat(contact_evidence["checked_at"])
    require(
        checked.tzinfo is not None and timedelta(0) <= now - checked <= timedelta(hours=1),
        "contact_clearance_stale",
    )
    # Fresh opt-out checks do not change the approved professional contact identity.
    # Factual templates can personalize routine messages without per-message approval.
    recipes = recipes or {}

    def approved_text(key, value):
        if digest(value) in manifest.answer_hashes.values():
            return True
        recipe = recipes.get(key, {})
        return (
            bool(recipe)
            and render_answer(manifest, recipe.get("template"), recipe.get("facts", {})) == value
        )

    require(
        approved_text("body", package.body) and approved_text("subject", package.subject),
        "outreach_text_unverified",
    )
    c = control(session, package.account)
    b = accounting(session, package.account, now)
    require(manifest.outreach_limit > 0, "campaign_outreach_disabled")
    require(
        now.astimezone(IST).weekday() < 5
        or (not manifest.outreach_weekdays_only and b.get("weekday_only") is False),
        "outreach_weekday_required",
    )
    if package.reply:
        from types import SimpleNamespace

        from app.campaigns.followups import validate_parent

        parent = validate_parent(
            session, package, SimpleNamespace(operation_id=operation_id), now, manifest
        )
        from app.models import CampaignBudget

        def unchanged_context(canonical):
            budget = canonical.get(CampaignBudget, budget_id)
            previous_hash = parent.data["approval"]["campaign_authority"]["manifest_sha256"]
            old = next(
                (
                    e["manifest"]
                    for e in budget.history
                    if e.get("kind") == "campaign_authority"
                    and e.get("manifest_sha256") == previous_hash
                ),
                None,
            )
            require(
                old is not None
                and all(
                    old[k] == manifest.model_dump(mode="json")[k]
                    for k in ("candidate_snapshot_sha256", "availability_sha256", "resume_hashes")
                ),
                "followup_candidate_context_changed",
            )

        if authority_sessions is None:
            unchanged_context(session)
        else:
            with authority_sessions() as canonical:
                unchanged_context(canonical)
    require(
        all(a.sha256 in manifest.outreach_resume_hashes for a in package.attachments),
        "outreach_resume_not_authorized",
    )
    raw = mime(package, operation_id, assets)
    return SendApproval(
        action="send_one_controlled_outreach",
        approved=True,
        owner="careerpilot",
        account=package.account,
        operation_id=operation_id,
        campaign_id=manifest.campaign_id,
        package_sha256=package.fingerprint(),
        raw_sha256=sha(raw),
        baseline_sha256=b["sha256"],
        contact_clearance_sha256=digest(contact_evidence),
        cutover_approval_sha256=c.data["cutover_approval"],
        starts_at=now,
        expires_at=min(now + timedelta(minutes=10), manifest.expires_at, b["expires_at"]),
        campaign_authority={
            **fence,
            **({"weekday_only": False} if not manifest.outreach_weekdays_only else {}),
            "contact": contact_evidence,
            "recipes": recipes,
            **(
                {"attachment_hashes": [a.sha256 for a in package.attachments]}
                if package.attachments
                else {}
            ),
        },
    )


def revalidate(session, package, approval, now, authority_sessions=None, assets=None):
    binding = approval.campaign_authority
    manifest, _ = read_authority(session, binding["budget_id"], now, binding, authority_sessions)
    require(manifest.campaign_id == approval.campaign_id, "campaign_identity_changed")
    expected = permission(
        session,
        binding["budget_id"],
        package,
        approval.operation_id,
        contact_evidence=binding["contact"],
        now=now,
        authority_sessions=authority_sessions,
        recipes=binding.get("recipes"),
        assets=assets,
    )
    require(
        expected.package_sha256 == approval.package_sha256
        and expected.raw_sha256 == approval.raw_sha256
        and expected.campaign_authority.get("weekday_only", True)
        == binding.get("weekday_only", True),
        "outreach_campaign_binding_changed",
    )
    return manifest.outreach_limit
