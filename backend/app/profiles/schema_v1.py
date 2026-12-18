"""Frozen Core definitions for candidate_0001. Add future changes in a new revision."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData(schema="candidate_local")
C = sa.Column
Integer = sa.Integer
S = sa.String


def stamp():
    return C("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def owner(parent="profiles"):
    return C("workspace", S(64), sa.ForeignKey(parent + ".workspace"), primary_key=True)


workspaces = sa.Table(
    "workspaces",
    metadata,
    C("workspace", S(64), primary_key=True),
    C("owner", S(100), unique=True, nullable=False),
    stamp(),
)

profiles = sa.Table(
    "profiles",
    metadata,
    owner("workspaces"),
    C("version", Integer, nullable=False),
    C("revision", Integer, nullable=False),
    C("preference_version", Integer, nullable=False),
    C("step", S(32), nullable=False),
    C("origin", S(16), nullable=False),
    C("completed", sa.Boolean, nullable=False),
    C("updated_at", sa.DateTime(timezone=True), nullable=False),
    stamp(),
    sa.CheckConstraint("version >= revision AND revision > 0 AND preference_version >= 1"),
)

versions = sa.Table(
    "profile_versions",
    metadata,
    owner(),
    C("revision", Integer, primary_key=True),
    C("timezone", S(64), nullable=False),
    C("reason", S(64), nullable=False),
    C("fingerprint", S(64), nullable=False),
    stamp(),
)


def version_key():
    return [
        C("workspace", S(64), primary_key=True),
        C("revision", Integer, primary_key=True),
        sa.ForeignKeyConstraint(
            ["workspace", "revision"], ["profile_versions.workspace", "profile_versions.revision"]
        ),
    ]


# Skills, projects and other claims share a common identity and provenance lifecycle.
facts = sa.Table(
    "candidate_facts",
    metadata,
    *version_key(),
    C("id", S(36), primary_key=True),
    C("kind", S(32), nullable=False),
    C("value", sa.Text, nullable=False),
    C("normalized", sa.Text, nullable=False),
    C("category", S(100)),
    C("proficiency", S(60)),
    C("status", S(16), nullable=False),
    C("source", S(20), nullable=False),
    C("metadata", JSONB, nullable=False),
    C("position", Integer, nullable=False),
    C("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status IN ('proposed','confirmed','verified','rejected','superseded')"),
    sa.CheckConstraint("status <> 'verified' OR source='legacy_verified'"),
    sa.UniqueConstraint("workspace", "revision", "position"),
)
sa.Index("candidate_by_kind", facts.c.workspace, facts.c.revision, facts.c.kind, facts.c.status)
sa.Index(
    "candidate_active_name",
    facts.c.workspace,
    facts.c.revision,
    facts.c.kind,
    facts.c.normalized,
    unique=True,
    postgresql_where=sa.text("kind IN ('skill','project') AND status IN ('confirmed','verified')"),
)


def fact_ref(field):
    return sa.ForeignKeyConstraint(
        ["workspace", "revision", field],
        ["candidate_facts.workspace", "candidate_facts.revision", "candidate_facts.id"],
    )


links = sa.Table(
    "project_skills",
    metadata,
    *version_key(),
    C("project", S(36), primary_key=True),
    C("skill", S(36), primary_key=True),
    fact_ref("project"),
    fact_ref("skill"),
    sa.CheckConstraint("project <> skill"),
)

windows = sa.Table(
    "availability",
    metadata,
    *version_key(),
    C("position", Integer, primary_key=True),
    C("track", S(64), nullable=False),
    C("start", sa.Date),
    C("end", sa.Date),
    C("duration_months", Integer),
    C("max_hours_per_week", sa.Float),
    C("max_hours_per_day", sa.Float),
    C("work_mode", S(16)),
    C("locations", JSONB, nullable=False),
    C("confirmed", sa.Boolean, nullable=False),
    sa.CheckConstraint('start <= "end"'),
    sa.CheckConstraint("max_hours_per_week > 0 AND max_hours_per_week <= 168"),
    sa.CheckConstraint("max_hours_per_day > 0 AND max_hours_per_day <= 24"),
)
sa.Index("candidate_track", windows.c.workspace, windows.c.revision, windows.c.track)

preferences = sa.Table(
    "preference_versions",
    metadata,
    owner(),
    C("version", Integer, primary_key=True),
    C("amount", sa.Numeric(15, 2)),
    C("currency", S(3)),
    C("period", S(12)),
    C("paid_only", sa.Boolean, nullable=False),
    C("unknown_pay", S(12), nullable=False),
    C("criteria", JSONB, nullable=False),
    stamp(),
    sa.CheckConstraint("amount >= 0"),
    sa.CheckConstraint("unknown_pay IN ('include','exclude','review')"),
)

resumes = sa.Table(
    "resume_versions",
    metadata,
    owner(),
    C("version", Integer, primary_key=True),
    C("sha256", S(64), nullable=False),
    C("source", S(16), nullable=False),
    C("document_id", S(64), nullable=False),
    stamp(),
    sa.UniqueConstraint("workspace", "sha256"),
    sa.CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'"),
)

imports = sa.Table(
    "legacy_import",
    metadata,
    owner("workspaces"),
    C("source_sha256", S(64), nullable=False),
    C("planning_version", Integer, nullable=False),
    C("counts", JSONB, nullable=False),
    C("target_sha256", S(64)),
    stamp(),
)
