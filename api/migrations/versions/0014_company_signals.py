"""daily hiring signals of watched companies

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEXTS = ("signal_kind", "signal_title", "signal_url", "careers_hash")


def upgrade() -> None:
    for name in TEXTS:
        op.add_column("companies", sa.Column(name, sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("signal_on", sa.Date(), nullable=True))
    op.add_column(
        "companies", sa.Column("signals_checked_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    for name in (*TEXTS, "signal_on", "signals_checked_at"):
        op.drop_column("companies", name)
