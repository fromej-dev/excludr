"""payment: whether it changed the project's plan

Revision ID: f6c3e9a5b8d2
Revises: e5b2d8f4a7c1
Create Date: 2026-12-28 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f6c3e9a5b8d2"
down_revision: str | Sequence[str] | None = "e5b2d8f4a7c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("payment") as batch_op:
        batch_op.add_column(
            sa.Column("applied", sa.Boolean(), server_default=sa.true(), nullable=False)
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("payment") as batch_op:
        batch_op.drop_column("applied")
