"""Trusted host binding for the authorized campaign; canonical ledgers remain authoritative."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.applications.domain import digest
from app.applications.production import BUDGET
from app.campaigns.authorization import require
from app.campaigns.contact_clearance import check_company
from app.campaigns.cycle import tick
from app.campaigns.outreach import permission
from app.campaigns.product_host import services
from app.campaigns.store import authority
from app.integrations.gmail_controlled_send import ControlledGmail, load_capability
from app.outreach import execution_ledger as ledger
from app.outreach.execution_domain import MessagePackage
from app.outreach.execution_models import Operation
from app.repositories.planning import state


class OperationalHost:
    def __init__(self, app, sessions, config, outreach_sessions):
        self.app, self.sessions, self.config = app, sessions, config
        self.outreach_sessions = outreach_sessions

    def status(self):
        from zoneinfo import ZoneInfo

        from sqlalchemy import select

        now = datetime.now(UTC)
        account = self.config["outreach_package"]["account"]
        with self.outreach_sessions() as s:
            c = ledger.control(s, account)
            p = c.data.get("prospective_policy", {})
            current = bool(p) and datetime.fromisoformat(
                p["starts_at"]
            ) <= now < datetime.fromisoformat(p["expires_at"])
            rows = s.scalars(
                select(Operation).where(Operation.account == ledger.account_key(account))
            ).all()
            used = ledger.usage(
                s,
                account,
                now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat(),
                prospective=True,
            )
            return {
                "outreach_stop": c.stopped,
                "policy_current": current,
                "outreach_active": not c.stopped and current,
                "scope": "careerpilot_prospective_only",
                "daily_limit": p.get("limit", 10),
                "outreach_weekdays_only": p.get("weekday_only") is not False,
                "remaining": max(0, p.get("limit", 10) - used) if current else 0,
                "accepted": sum(r.status == "accepted" for r in rows),
                "initial_emails": sum(
                    r.status == "accepted" and not r.data["package"].get("reply") for r in rows
                ),
                "followups_accepted": sum(
                    r.status == "accepted" and bool(r.data["package"].get("reply")) for r in rows
                ),
                "delivery_confirmed": sum(r.data.get("delivery") == "delivered" for r in rows),
                "uncertain": sum(r.status in {"dispatching", "uncertain"} for r in rows),
                "legacy_unknowns_preserved": True,
                "monitoring_enabled": self.config.get("monitoring_enabled", False),
            }

    def asset(self, expected):
        path = self.config["asset_paths"].get(expected)
        require(path is not None, "approved_asset_path_required")
        require(Path(path).stat().st_size <= 5_000_000, "approved_asset_size_limit")
        raw = Path(path).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == expected, "approved_asset_changed")
        asset = next((a for a in self.config["assets"].values() if a["sha256"] == expected), None)
        require(
            asset is not None and asset.get("status") == "verified",
            "approved_asset_metadata_required",
        )
        return {"name": asset["filename"], "mimeType": "application/pdf", "buffer": raw}

    def email_assets(self, package):
        """Read only configured, verified assets; never a message/page-supplied path."""
        values = {}
        for attachment in package.attachments:
            loaded = self.asset(attachment.sha256)
            raw = loaded["buffer"]
            require(
                loaded["name"] == attachment.filename and len(raw) == attachment.size_bytes,
                "outreach_asset_metadata_changed",
            )
            require(
                self.config.get("outreach_resume_pages", {}).get(attachment.sha256) == 1
                and raw.startswith(b"%PDF-"),
                "one_page_verified_resume_required",
            )
            values[attachment.filename] = raw
        return values

    def enroll_contacts(self):
        from app.campaigns.contact_discovery import candidates
        from app.campaigns.execution import control
        from app.campaigns.store import activate_production

        found = candidates(self.app.state.catalog, self.config)
        if self.config.get("prospecting_enabled"):
            from sqlalchemy import select

            from app.campaigns.contact_verification import effective
            from app.campaigns.prospects import enquiries
            from app.models import RecruiterContact

            with self.sessions() as s:
                contacts = effective(
                    list(s.scalars(select(RecruiterContact))),
                    state(s).data.get("contact_verification", {}),
                )
                found += enquiries(contacts, self.config, datetime.now(UTC))
        with self.outreach_sessions() as s:
            from sqlalchemy import select

            recorded = set(s.scalars(select(Operation.id)))
        with self.sessions.begin() as s:
            manifest, _ = authority(s, BUDGET, "outreach", datetime.now(UTC))
            row = state(s)
            old = row.data.get("outreach_candidates", [])
            by_id = {x["operation_id"]: x for x in old}
            fresh = [
                item
                for item in found
                if item["operation_id"] not in recorded
                and (
                    item["operation_id"] not in by_id
                    or digest(item) != digest(by_id[item["operation_id"]])
                )
            ]
            if not fresh:
                return
            # Existing production activation machinery fences every amended scope. No
            # concurrent browser work may be admitted while an operator enrollment occurs.
            if not control(s).stopped:
                return  # Defer new enrollment; already enrolled outreach remains independent.
            amended = manifest.model_copy(deep=True)
            for item in fresh:
                p = MessagePackage.model_validate(item["package"])
                amended.verified_contact_hashes.append(digest(item["contact"]))
                for field in ("body", "subject"):
                    amended.answer_hashes[item["operation_id"] + ":" + field] = digest(
                        getattr(p, field)
                    )
            activate_production(
                s,
                amended,
                {
                    "approved": True,
                    "actor": "user",
                    "action": "activate_campaign_execution",
                    "manifest_sha256": amended.fingerprint(),
                    "approval_record_sha256": self.config["approval_sha256"],
                },
            )
            row.data = {
                **row.data,
                "outreach_candidates": list(
                    {**by_id, **{x["operation_id"]: x for x in fresh}}.values()
                ),
                "campaign_runtime": {
                    **row.data.get("campaign_runtime", {}),
                    "manifest_sha256": amended.fingerprint(),
                },
            }
            row.version += 1

    def outreach(self):
        # Source enumeration is independent of a stopped or unsupported application channel.
        self.enroll_contacts()
        with self.sessions.begin() as s:
            queued = state(s).data.get("outreach_candidates", [])
        initial = {
            "package": self.config["outreach_package"],
            "contact": self.config["outreach_contact"],
            "operation_id": self.config["outreach_operation_id"],
        }
        with self.outreach_sessions() as s:
            from sqlalchemy import select

            recorded = set(s.scalars(select(Operation.id)))
        outcomes = []
        eligible = [item for item in [initial, *queued] if item["operation_id"] not in recorded]
        for item in eligible[:10]:
            try:
                outcomes.append(self.send_candidate(item))
            except Exception:
                outcomes.append(
                    {
                        "operation_id": item["operation_id"],
                        "status": "clearance_stop_or_reconciliation_required",
                    }
                )
        return {"status": "completed", "outcomes": outcomes}

    def send_candidate(self, item):
        cfg = self.config
        p = MessagePackage.model_validate(item["package"])
        key = item["operation_id"]
        chat = item.get("_chat_binding")

        def verify_chat(binding):
            from app.campaigns.chat_outreach import check_request

            require(binding == chat, "chat_request_identity_conflict")
            check_request(self, binding, key)

        with self.outreach_sessions.begin() as s:
            old = s.get(Operation, key)
            if old:
                require(
                    old.account == ledger.account_key(p.account)
                    and old.data["package"]["recipient"] == p.recipient,
                    "operation_replay_conflict",
                )
                # Even a reserved operation is never silently replayed after interruption.
                return {**ledger.snapshot(old), "replayed_without_dispatch": True}
            require(not ledger.control(s, p.account).stopped, "outreach_stop_active")
        if chat is not None:
            verify_chat(chat)
        # An already recorded operation returns above: adding an attachment can never
        # reopen an old send or silently change a pending/uncertain package.
        family = cfg.get("outreach_attachment_family")
        if family:
            from app.outreach.execution_domain import Asset

            require(family in {"ai", "sde"} and family in cfg["assets"], "verified_resume_required")
            asset = cfg["assets"][family]
            loaded = self.asset(asset["sha256"])
            p = p.model_copy(
                update={
                    "attachments": [
                        Asset(
                            filename=loaded["name"],
                            sha256=asset["sha256"],
                            size_bytes=len(loaded["buffer"]),
                        )
                    ]
                }
            )
        assets = self.email_assets(p)
        observed = datetime.fromisoformat(
            item.get("source_observed_at", "1970-01-01T00:00:00+00:00")
        )
        require(
            observed.tzinfo is not None
            and timedelta(0) <= datetime.now(UTC) - observed < timedelta(days=1),
            "official_contact_evidence_stale",
        )
        with httpx.Client(follow_redirects=False, timeout=20) as client:
            contact = check_company(client, Path(cfg["client_json"]), p.account, item["contact"])
            now = datetime.now(UTC)
            with self.outreach_sessions.begin() as s:
                approval = permission(
                    s,
                    BUDGET,
                    p,
                    key,
                    contact_evidence=contact,
                    now=now,
                    authority_sessions=self.sessions,
                    assets=assets,
                )
                reservation = ledger.reserve(
                    s,
                    p,
                    approval,
                    authority_sessions=self.sessions,
                    assets=assets,
                    chat_binding=chat,
                )
                if reservation.get("replayed_without_dispatch"):
                    return reservation
            transport = ControlledGmail(
                client,
                lambda a, capability: load_capability(
                    Path(cfg["client_json"]), a, client, capability
                ),
                assets=assets,
            )
            return ledger.dispatch(
                self.outreach_sessions,
                key,
                transport,
                verify_chat=verify_chat,
                authority_sessions=self.sessions,
                assets=assets,
            )

    def run_cycle(self):
        # Session-level PostgreSQL lock covers source requests, both tracks and both channels.
        # A disconnected worker releases it; persisted dispatch intent still prohibits retry.
        with self.sessions.kw["bind"].connect() as connection:
            locked = connection.scalar(
                text("SELECT pg_try_advisory_lock(hashtextextended('autonomous-hourly-host',0))")
            )
            connection.commit()
            if not locked:
                return {"status": "already_running"}
            try:
                return self._run()
            finally:
                connection.execute(
                    text("SELECT pg_advisory_unlock(hashtextextended('autonomous-hourly-host',0))")
                )
                connection.commit()

    def monitor(self):
        from app.campaigns.monitoring import run

        return run(self.sessions, self.outreach_sessions, self.config)

    def followups(self):
        from sqlalchemy import select

        from app.campaigns.followups import planned, process_due

        # Explicit activation remains separate from preparation. Each send goes through
        # the same reserve/dispatch/STOP/approval pipeline; no alternative Gmail endpoint.
        with self.sessions.begin() as s:
            manifest, _ = authority(s, BUDGET, "outreach", datetime.now(UTC))
        with self.outreach_sessions() as s:
            rows = s.scalars(
                select(Operation).where(
                    Operation.account
                    == ledger.account_key(self.config["outreach_package"]["account"])
                )
            ).all()
            schedule = planned(rows, manifest.expires_at, manifest.followup_policy)
            outcomes = process_due(self, rows, schedule, manifest)
        with self.sessions.begin() as s:
            row = state(s)
            row.data = {**row.data, "followup_schedule": schedule}
            row.version += 1
        return {"status": "checked", "planned": len(schedule), "outcomes": outcomes}

    def _run(self):
        now = datetime.now(UTC)
        with self.sessions.begin() as s:
            manifest, _ = authority(s, BUDGET, "discover", now)
            row = state(s)
            previous = row.data.get("campaign_runtime", {}).get("last_started_at")
            if previous and now - datetime.fromisoformat(previous) < timedelta(minutes=59):
                return {"status": "hourly_cooldown"}
            runtime = {**row.data.get("campaign_runtime", {}), "last_started_at": now.isoformat()}
            discovery_at = row.data.get("discovery_started_at")
            discovery_fresh = (
                discovery_at is not None
                and now - datetime.fromisoformat(discovery_at) < timedelta(minutes=55)
                and row.data.get("discovery_status", "").startswith("complete")
            )
            row.data, row.version = {**row.data, "campaign_runtime": runtime}, row.version + 1
        report = {
            "at": now.isoformat(),
            "campaign_id": manifest.campaign_id,
            "expires_at": manifest.expires_at.isoformat(),
            "tracks": {},
            "monitoring": "disabled",
        }
        try:
            report["discovery"] = (
                {"status": "fresh_snapshot_reused"}
                if discovery_fresh
                else self.app.state.discovery_refresh()
            )
        except Exception:
            report["discovery"] = {"status": "source_or_budget_exception"}
        if self.config.get("incremental_contact_verification"):
            try:
                from app.campaigns.contact_verification import verify_window

                report["contact_verification"] = verify_window(self)
            except Exception:
                report["contact_verification"] = {"status": "verification_unavailable"}
        # Failures in one channel or track never grant authority to, or stop, another.
        for track in ("summer_2027", "six_month_remote"):
            try:
                service = services(
                    self.app,
                    self.sessions,
                    BUDGET,
                    approved_facts=self.config["approved_facts"],
                    assets=self.config["assets"],
                    adapters=self.config["adapters"],
                    asset_loader=self.asset,
                    outreach=lambda: [],
                    monitor=lambda: None,
                    track=track,
                    consent_texts=self.config.get("consent_texts", {}),
                )
                report["tracks"][track] = tick(self.sessions, BUDGET, service)
            except Exception:
                report["tracks"][track] = {"status": "stop_or_scope_exception"}
        try:
            report["outreach"] = self.outreach()
        except Exception:
            report["outreach"] = {"status": "clearance_stop_or_reconciliation_required"}
        if self.config.get("monitoring_enabled"):
            try:
                report["monitoring"] = self.monitor()
            except Exception:
                report["monitoring"] = {"status": "unavailable_followups_blocked"}
        if self.config.get("staged_outreach_approval_sha256"):
            try:
                from app.campaigns.outreach_stages import adjust

                report["sending_health"] = adjust(self, report["monitoring"], now=datetime.now(UTC))
            except Exception:
                report["sending_health"] = {"status": "not_verified"}
        try:
            report["followups"] = self.followups()
        except Exception:
            report["followups"] = {"status": "blocked"}
        with self.sessions.begin() as s:
            row = state(s)
            history = [*row.data.get("operational_reports", []), report][-168:]
            row.data, row.version = {**row.data, "operational_reports": history}, row.version + 1
        return report


def factory(path):
    """Operator-only private configuration. No secrets, paths or URLs supplied by HTTP."""
    config = json.loads(Path(path).read_text("utf-8"))
    require(type(config.get("monitoring_enabled")) is bool, "monitoring_configuration_required")
    from app.integrations.google_readonly import secure_vault

    url = secure_vault().get_password("CareerPilot.OutreachDatabase.v1", "runtime")
    # The restricted outreach role permits four connections across both private hosts.
    # Reserve two for execution, one for workspace reads and one for operator checks.
    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
        pool_size=2,
        max_overflow=0,
        pool_timeout=10,
        pool_pre_ping=True,
    )
    require(
        engine.url.database == "careerpilot_outreach_pilot"
        and engine.url.host in {"127.0.0.1", "localhost"},
        "dedicated_outreach_ledger_required",
    )
    outreach_sessions = sessionmaker(engine)
    # Config does not itself install grants, release STOP or activate a schedule.
    return lambda app, sessions: OperationalHost(app, sessions, config, outreach_sessions)
