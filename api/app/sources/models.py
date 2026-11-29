from datetime import datetime

from sqlalchemy import CheckConstraint, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record

# Where a job can come from (D-056). Gmail alerts arrive in Phase 12.
SOURCE_KINDS = ("greenhouse", "lever", "ashby", "manual", "email_alert")
SOURCE_STATES = ("ok", "paused", "error")


def one_of(column: str, values: tuple[str, ...]) -> str:
    """The SQL of a check that a column holds one of these values."""
    return f"{column} IN (" + ", ".join(f"'{value}'" for value in values) + ")"


class Source(Record, Base):
    """One row per adapter, shared by everyone. Created by a migration, never by the app."""

    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(one_of("kind", SOURCE_KINDS), name="kind"),
        CheckConstraint(one_of("status", SOURCE_STATES), name="status"),
    )

    kind: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text, server_default="ok")
    last_run_at: Mapped[datetime | None]
    last_ok_at: Mapped[datetime | None]
    # A short reason, never a secret or a response body.
    last_error: Mapped[str | None] = mapped_column(Text)
    next_retry_at: Mapped[datetime | None]
    # What the last reading brought (FR-032).
    last_run_jobs: Mapped[int | None] = mapped_column(Integer)
    last_run_errors: Mapped[int | None] = mapped_column(Integer)
