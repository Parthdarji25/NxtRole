import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record

STAGES = ("saved", "applied", "interview", "offer", "closed")
CLOSED_REASONS = ("rejected", "withdrawn", "ghosted", "declined", "accepted")


class Application(Record, Base):
    """One card of the pipeline: a job the owner is applying for. NxtRole never applies for
    them (golden rule 3). Everything on the card changes through history, under one version."""

    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('saved', 'applied', 'interview', 'offer', 'closed')", name="stage"
        ),
        CheckConstraint(
            "closed_reason IN ('rejected', 'withdrawn', 'ghosted', 'declined', 'accepted')",
            name="closed_reason",
        ),
        # A job can be applied to again once the earlier card is closed.
        Index(
            "uq_applications_open",
            "user_id",
            "job_id",
            unique=True,
            postgresql_where=text("stage <> 'closed' AND NOT removed"),
        ),
        Index("ix_applications_user_id_stage", "user_id", "stage"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(Text, server_default="applied")
    closed_reason: Mapped[str | None] = mapped_column(Text)
    # When the card reached its present stage.
    stage_at: Mapped[datetime] = mapped_column(server_default=func.now())
    applied_at: Mapped[datetime | None]
    # The first reply of any kind: what reply rates count.
    replied_at: Mapped[datetime | None]
    notes: Mapped[str] = mapped_column(Text, server_default="")
    # [{id, kind, date, time, tz, status, outcome, was}], times as written in the invite.
    rounds: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'"))
    offer: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # {nudge_1_sent, nudge_2_sent, snoozed_until}: what the owner did about following up.
    followup: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    profile_version: Mapped[int | None]
    reapply_of_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL")
    )
    # Deleted by the owner: kept so that it can be undone and history stays true.
    removed: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default=text("1"))
