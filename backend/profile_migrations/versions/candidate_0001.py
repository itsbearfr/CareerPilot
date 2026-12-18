"""Add local profile ownership after the existing public 0005 prerequisite."""

from alembic import op
from app.profiles.schema_v1 import metadata

revision = "candidate_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    raise RuntimeError("disable_profiles_and_retain_history")
