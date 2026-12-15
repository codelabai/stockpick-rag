"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
"""
import sqlalchemy as sa
from alembic import op

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}


def upgrade() -> None:
    schema = op.get_context().opts["version_table_schema"]
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    schema = op.get_context().opts["version_table_schema"]
    ${downgrades if downgrades else "pass"}
