"""email codes replace passwords

Drops every password hash. A downgrade cannot bring them back: accounts then exist
without a usable password.

Revision ID: f7c1b9e3a5d8
Revises: f6c3e9a5b8d2
Create Date: 2026-12-28 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f7c1b9e3a5d8"
down_revision: str | Sequence[str] | None = "f6c3e9a5b8d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "emailcode",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("challenge_id", sa.String(length=64), nullable=False),
        sa.Column("purpose", sa.String(length=20), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("code_hash", sa.String(length=64), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_emailcode_challenge_id"), "emailcode", ["challenge_id"], unique=True
    )
    op.create_index(op.f("ix_emailcode_email"), "emailcode", ["email"])
    op.create_index(op.f("ix_emailcode_user_id"), "emailcode", ["user_id"])
    op.create_index(op.f("ix_emailcode_created_at"), "emailcode", ["created_at"])
    with op.batch_alter_table("user") as batch_op:
        batch_op.drop_column("hashed_password")


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("user") as batch_op:
        # An empty hash never matches a password
        batch_op.add_column(
            sa.Column(
                "hashed_password",
                sa.String(length=1024),
                server_default="",
                nullable=False,
            )
        )
    op.drop_table("emailcode")
