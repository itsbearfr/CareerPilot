"""One explicitly prepared local database and document tree. No provider login."""

import re
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select, text

from app.dashboard import ownership
from app.repositories.planning import PlanningState, ProductBase
from app.workbench.accounts import Accounts, Principal

NAME = "careerpilot_personal"
ROLE = "careerpilot_local"
PURPOSE = "careerpilot-personal-local-v1"
ROOT = Path(__file__).resolve().parents[3]
CHAINS = {
    "migrations": ("public", "alembic_version", "0005"),
    "browser_migrations": ("browser_local", "alembic_version", "browser_0002"),
    "outreach_migrations": ("outreach_execution", "alembic_version", "outreach_0002"),
    "pilot_migrations": ("pilot", "pilot_alembic_version", "pilot_0001"),
    "profile_migrations": ("candidate_local", "alembic_version", "candidate_0001"),
}


def require(condition):
    if not condition:
        raise PermissionError("personal_workspace_unavailable")


def target(c):
    url = c.engine.url
    require(
        url.drivername == "postgresql+psycopg"
        and url.host == "127.0.0.1"
        and url.username == ROLE
        and url.database == NAME
        and url.port
        and not url.query
    )
    row = c.execute(
        text("""
        SELECT current_database(),current_user,session_user,pg_get_userbyid(datdba),
        shobj_description(d.oid,'pg_database'),inet_server_addr()::text,inet_server_port(),
        NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls),
        current_setting('server_version_num')::int / 10000
        FROM pg_database d JOIN pg_roles r ON r.rolname=current_user
        WHERE datname=current_database()
    """)
    ).one()
    require(
        row[:5] == (NAME, ROLE, ROLE, ROLE, PURPOSE)
        and row[5].split("/")[0] == "127.0.0.1"
        and row[6:] == (url.port, True, 17)
    )


def identity(root):
    require(root.is_absolute() and root.resolve() == root and root.is_dir())
    marker = root / ".personal"
    require(marker.resolve() == marker and marker.is_file() and marker.stat().st_size == 32)
    value = marker.read_text("ascii")
    require(re.fullmatch("[a-f0-9]{32}", value))
    return Principal("personal", value)


def check(c, root):
    target(c)
    user = identity(root)
    expected = ownership.namespace(user)
    require(c.scalar(text("select to_regclass('dashboard_local.planning_state')")))
    binding = c.scalar(select(PlanningState.data).where(PlanningState.id == ownership.MARKER))
    require(binding == {"owner": expected})
    store = root / "documents"
    require(store.resolve() == store and store.is_dir())
    path = ownership.storage(store, user)
    require(path.is_dir())
    for schema, table, head in CHAINS.values():
        require(
            c.scalars(text(f'SELECT version_num FROM "{schema}"."{table}" LIMIT 2')).all() == [head]
        )
    return user


def expand(c):
    from alembic import command
    from alembic.config import Config

    for chain in CHAINS:
        config = Config()
        base = ROOT / "backend"
        config.set_main_option("script_location", str(base / "personal_migrations"))
        config.set_main_option("version_locations", str(base / chain / "versions"))
        config.attributes.update(connection=c, chain=chain)
        command.upgrade(config, "head")


def prepare(engine, root):
    """Explicit fresh preparation only. All five heads and ownership commit together."""
    require(root.is_absolute() and root.resolve() == root and root.parent.is_dir())
    with engine.begin() as c:
        target(c)
        require(c.scalar(text("select pg_try_advisory_xact_lock(710051229)")))
        if c.scalar(text("select to_regclass('dashboard_local.planning_state')")):
            return check(c, root)
        require(
            not c.scalar(
                text("""
            SELECT EXISTS (SELECT FROM pg_namespace WHERE nspname NOT LIKE 'pg_%'
                AND nspname NOT IN ('information_schema','public'))
              OR EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace)
              OR EXISTS (SELECT FROM pg_proc WHERE pronamespace='public'::regnamespace)
        """)
            )
        )
        if not root.exists():
            root.mkdir()
            with (root / ".personal").open("x", encoding="ascii") as out:
                out.write(uuid4().hex)
        user = identity(root)
        require({x.name for x in root.iterdir()} <= {".personal", "documents"})
        docs = root / "documents"
        require(docs.resolve() == docs)
        docs.mkdir(exist_ok=True)
        folder = ownership.storage(docs, user)
        folder.mkdir(exist_ok=True)
        require(list(docs.iterdir()) == [folder] and not any(folder.iterdir()))
        c.execute(text("CREATE SCHEMA dashboard_local"))
        ProductBase.metadata.create_all(c)
        c.execute(
            PlanningState.__table__.insert().values(
                id=ownership.MARKER, version=1, data={"owner": ownership.namespace(user)}
            )
        )
        expand(c)
        return check(c, root)


class LocalAccounts(Accounts):
    """Same short-lived launcher grant as the local workspace host, no password store."""

    def __init__(self, user, token):
        self.until = time.monotonic() + 8 * 3600
        super().__init__(
            lambda value: (
                user
                if time.monotonic() < self.until
                and isinstance(value, str)
                and value.isascii()
                and secrets.compare_digest(token, value)
                else None
            ),
            {user},
            enabled=True,
        )


@contextmanager
def open_workspace(engine, root):
    from app.dashboard.api import create_dashboard

    with engine.connect() as c:
        user = check(c, root)
        require(c.scalar(text("select pg_try_advisory_lock(710051253)")))
        c.commit()
        token = secrets.token_urlsafe(36)
        accounts = LocalAccounts(user, token)
        try:
            product = create_dashboard(
                engine,
                secrets.token_urlsafe(36),
                port=8022,
                accounts=accounts,
                principal=user,
                storage_root=root / "documents",
                profiles_enabled=True,
                aurora_enabled=True,
                aurora_connected=True,
                catalog=[],
            )
            yield ownership.WorkspaceHost(accounts, [product]), token
        finally:
            accounts.enabled = False
            accounts.memberships.clear()
            c.execute(text("select pg_advisory_unlock(710051253)"))
            c.commit()
