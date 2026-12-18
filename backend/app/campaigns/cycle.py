"""Bounded run-once campaign progression; scheduling never grants authority.

Services are existing discovery/matching/preparation/browser/Gmail/monitor adapters,
injected by the host. No worker resumes uncertain operations and no default live host
is registered. Repeated ticks use the same canonical job identities and reservations.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.applications.budgets import reserve, settle
from app.applications.domain import ApplicationError, Owner, digest
from app.campaigns.store import authority
from app.repositories.planning import state


@dataclass
class Services:
    discover: Callable
    evaluate: Callable
    prepare: Callable
    apply: Callable
    outreach: Callable
    monitor: Callable
    production: bool = False


def tick(sessions, budget_id, services, *, clock=lambda: datetime.now(UTC)):
    with sessions.begin() as s:
        if services.production:
            from app.campaigns.execution import control

            if control(s).stopped:
                raise ApplicationError("campaign_stop_active")
        manifest, fence = authority(s, budget_id, "discover", clock())
        if manifest.mode == "production":
            from app.campaigns.execution import control

            if not services.production or control(s).stopped:
                raise ApplicationError("production_campaign_host_not_activated")
        elif services.production:
            raise ApplicationError("production_services_cannot_consume_local_grant")
    report = {
        "campaign_id": manifest.campaign_id,
        "manifest_sha256": manifest.fingerprint(),
        "at": clock().isoformat(),
        "evaluated": 0,
        "prepared": 0,
        "results": [],
        "interventions": [],
        "outreach": [],
        "monitor": None,
        "external_actions": services.production,
    }

    def check(action):
        with sessions.begin() as s:
            if services.production:
                from app.campaigns.execution import control

                if control(s).stopped:
                    raise ApplicationError("campaign_stop_active")
            authority(s, budget_id, action, clock(), fence)

    def spend(s, kind, identity):
        if not services.production:
            return reserve(s, budget_id, kind, identity, Owner.CAREERPILOT, clock())
        from zoneinfo import ZoneInfo

        from sqlalchemy import select

        from app.applications.budgets import usage
        from app.applications.planning_budget import completed
        from app.models import BudgetReservation

        old = s.scalar(
            select(BudgetReservation).where(
                BudgetReservation.budget_id == budget_id,
                BudgetReservation.kind == kind,
                BudgetReservation.work_key == identity,
            )
        )
        if old:
            return old
        ceiling = manifest.evaluation_limit if kind == "eligibility" else manifest.preparation_limit
        day = clock().astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        authority(s, budget_id, "evaluate" if kind == "eligibility" else "prepare", clock(), fence)
        if usage(s, budget_id, kind, day) >= ceiling:
            raise ApplicationError("campaign_budget_exhausted")
        return completed(s, kind, identity, digest(identity))

    def complete(s, identity, evidence):
        if not services.production:
            settle(s, identity, "confirmed", "sandbox://campaign/" + evidence, now=clock())

    eligible = []
    # Discovery adapters enforce their own source budgets and policies, separately from 200/50.
    try:
        opportunities = iter(services.discover())
        seen = set()
        for index, opportunity in enumerate(opportunities):
            if index >= 200:
                break
            key = opportunity["key"]
            if key in seen:
                continue
            seen.add(key)
            try:
                check("evaluate")
                # Durable operation identities prevent repeat evaluation/preparation spending.
                with sessions.begin() as s:
                    planning = state(s)
                    evaluation_key = digest(
                        [
                            key,
                            opportunity.get("track"),
                            manifest.candidate_snapshot_sha256,
                            opportunity.get("evidence_sha256"),
                        ]
                    )
                    identity = opportunity.get("evaluation_work_keys", {}).get(
                        opportunity.get("track"), "cycle:" + evaluation_key
                    )
                    held = spend(s, "eligibility", identity)
                    cache = dict(planning.data.get("campaign_evaluations", {}))
                    evaluation = cache.get(evaluation_key)
                    if evaluation is None:
                        evaluation = services.evaluate(opportunity)
                        cache[evaluation_key] = evaluation
                        planning.data = {**planning.data, "campaign_evaluations": cache}
                        planning.version += 1
                        complete(s, held.id, "evaluation")
                        report["evaluated"] += 1
                if evaluation["eligibility"] != "eligible":
                    report["interventions"].append(
                        {"key": key, "reason": "eligibility_" + evaluation["eligibility"]}
                    )
                    continue
                eligible.append((opportunity, evaluation, evaluation_key))
            except (ApplicationError, ValueError):
                report["interventions"].append(
                    {"key": key, "reason": "scope_capacity_or_portal_intervention"}
                )
            except Exception:
                # Do not retry a possibly executed action, nor classify it as not attempted.
                report["interventions"].append(
                    {"key": key, "reason": "operation_reconciliation_required"}
                )
    except Exception:
        report["interventions"].append({"key": "discovery", "reason": "source_unavailable"})
    for opportunity, evaluation, evaluation_key in sorted(
        eligible, key=lambda item: (-item[1].get("score", 0), item[0]["key"])
    ):
        key = opportunity["key"]
        try:
            check("prepare")
            with sessions.begin() as s:
                held = spend(s, "preparation", "cycle:" + evaluation_key)
                preparation_id = held.id
            # Preparation must be idempotent by opportunity key. It may open its own
            # transaction and return a prior package/job, never an additional attempt.
            prepared = services.prepare(opportunity, evaluation)
            with sessions.begin() as s:
                complete(s, preparation_id, "preparation")
            report["prepared"] += 1
            check("apply")
            result = services.apply(prepared)
            report["results"].append({"key": key, "result": result})
        except (ApplicationError, ValueError):
            report["interventions"].append(
                {"key": key, "reason": "scope_capacity_or_portal_intervention"}
            )
        except Exception:
            report["interventions"].append(
                {"key": key, "reason": "operation_reconciliation_required"}
            )
    for action in ("outreach", "monitor"):
        if action not in manifest.actions:
            continue
        try:
            check(action)
            report[action] = getattr(services, action)()
        except Exception:
            report["interventions"].append({"key": action, "reason": "channel_not_ready"})
    check("report")
    with sessions.begin() as s:
        row = state(s)
        from zoneinfo import ZoneInfo

        from app.applications.budgets import usage

        day = clock().astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        report["day"] = day
        report["daily_usage"] = {
            kind: usage(s, budget_id, kind, day)
            for kind in ("eligibility", "preparation", "submission")
        }
        # Only counts/safe outcome identifiers belong here; service exceptions are never logged.
        data = dict(row.data)
        reports = [*data.get("campaign_reports", []), report][-31:]
        data["campaign_reports"] = reports
        daily = {**data.get("campaign_daily_reports", {}), day: report}
        data["campaign_daily_reports"] = {k: daily[k] for k in sorted(daily)[-31:]}
        row.data, row.version = data, row.version + 1
    return report
