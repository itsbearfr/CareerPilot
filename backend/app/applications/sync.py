from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import func, select, text

from app.applications.domain import ApplicationError, Owner, digest
from app.applications.service import Command, event_lock, execute
from app.models import ApplicationHistory, QueueInbox, QueueOutbox


def synchronize(sessions, adapter, now=None):
    now = now or datetime.now(UTC)
    summary = {"imported": 0, "published": 0, "conflicts": 0, "pending": 0}
    with sessions.begin() as session:
        if getattr(adapter, "integration_sandbox", False):
            url = session.get_bind().url
            if (
                url.database != "careerpilot_integration_sandbox"
                or url.host not in {"127.0.0.1", "localhost"}
                or url.get_backend_name() != "postgresql"
            ):
                raise ApplicationError("isolated_sheet_database_required")
        # Serialize sync workers; each application command also uses its own row lock.
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('sandbox-sheet-sync', 0))")
        )
        for application_id, raw in adapter.events():
            fingerprint = digest({"application_id": application_id, "command": raw})
            try:
                command = Command.model_validate(raw)
            except ValidationError:
                summary["conflicts"] += 1
                key = "invalid:" + fingerprint
                if session.get(QueueInbox, key) is None:
                    session.add(
                        QueueInbox(
                            event_id=key,
                            fingerprint=fingerprint,
                            outcome="conflict",
                            error_code="invalid_command",
                            received_at=now,
                        )
                    )
                    session.flush()
                continue
            event_lock(session, command.event_id)
            old = session.get(QueueInbox, command.event_id)
            if old:
                if old.fingerprint != fingerprint:
                    key = "collision:" + fingerprint
                    if session.get(QueueInbox, key) is None:
                        session.add(
                            QueueInbox(
                                event_id=key,
                                fingerprint=fingerprint,
                                outcome="conflict",
                                error_code="event_payload_changed",
                                received_at=now,
                            )
                        )
                        session.flush()
                    summary["conflicts"] += 1
                continue
            outcome, error = "applied", None
            try:
                with session.begin_nested():
                    # Sheet consumers can request claims/results only. Manual approvals are local.
                    if command.actor not in {
                        Owner.BEAR,
                        Owner.CAREERPILOT,
                    } or command.action not in {"claim", "result"}:
                        raise ApplicationError("sheet_command_not_allowed")
                    if session.scalar(
                        select(QueueOutbox.id)
                        .where(
                            QueueOutbox.application_id == application_id,
                            QueueOutbox.payload["_destination"].as_string() == "browser.preview",
                        )
                        .limit(1)
                    ):
                        raise ApplicationError("browser_application_not_sheet_dispatchable")
                    execute(session, application_id, command, now)
            except ApplicationError as exc:
                outcome, error = "conflict", str(exc)
                summary["conflicts"] += 1
            else:
                summary["imported"] += 1
            session.add(
                QueueInbox(
                    event_id=command.event_id,
                    fingerprint=fingerprint,
                    outcome=outcome,
                    error_code=error,
                    received_at=now,
                )
            )
            session.flush()
        outbox = session.scalars(
            select(QueueOutbox)
            .where(
                QueueOutbox.delivered.is_(False),
                func.coalesce(QueueOutbox.payload["_destination"].as_string(), "sheets")
                == "sheets",
                QueueOutbox.application_id.not_in(
                    select(QueueOutbox.application_id).where(
                        QueueOutbox.payload["_destination"].as_string() == "browser.preview"
                    )
                ),
            )
            .order_by(QueueOutbox.application_id, QueueOutbox.version)
            .with_for_update()
        ).all()
        blocked_apps = set()
        for message in outbox:
            if message.application_id in blocked_apps:
                summary["pending"] += 1
                continue
            known = {
                h.version: h.result
                for h in session.scalars(
                    select(ApplicationHistory).where(
                        ApplicationHistory.application_id == message.application_id
                    )
                )
            }
            message.attempts += 1
            try:
                adapter.publish(message.payload, known)
            except ApplicationError as exc:
                message.error_code = str(exc)
                blocked_apps.add(message.application_id)
                summary["pending"] += 1
            else:
                message.delivered, message.error_code = True, None
                summary["published"] += 1
    return summary
