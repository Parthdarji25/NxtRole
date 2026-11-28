import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.sources.models import one_of

LEVELS = ("high", "check", "risky")


class TrustCheck(Record, Base):
    """The result of one version of the trust rules on one job."""

    __tablename__ = "trust_checks"
    __table_args__ = (
        CheckConstraint(one_of("level", LEVELS), name="level"),
        UniqueConstraint("job_id", "rules_version", name="uq_trust_checks_job_id_rules_version"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    rules_version: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(Text)
    # One entry for each rule that ran, with its evidence (FR-055).
    signals: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # Only "specific description", and only on jobs that are not Risky (FR-054).
    ai_signal: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    checked_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TrustReport(Record, Base):
    """ "Wrong call? Tell us": the rule the owner disagrees with (FR-059)."""

    __tablename__ = "trust_reports"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'test_added')", name="status"),
        Index("ix_trust_reports_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    rule: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="open")
