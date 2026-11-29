import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record

STAGES = ("saved", "applied", "interview", "offer", "closed")


class Application(Record, Base):
    """A job the owner is applying for. NxtRole never applies for them (golden rule 3)."""

    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('saved', 'applied', 'interview', 'offer', 'closed')", name="stage"
        ),
        UniqueConstraint("user_id", "job_id", name="uq_applications_user_id_job_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(Text, server_default="applied")
    applied_at: Mapped[datetime | None]
    version: Mapped[int] = mapped_column(server_default=text("1"))
