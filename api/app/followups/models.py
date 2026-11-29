import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class FollowUpDraft(Record, Base):
    """A follow-up message written by AI, waiting for the owner to copy. Never sent."""

    __tablename__ = "follow_up_drafts"
    __table_args__ = (
        CheckConstraint("kind IN ('nudge_1', 'nudge_2')", name="kind"),
        UniqueConstraint("application_id", "kind", name="uq_follow_up_drafts_application_id_kind"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text, server_default="")
    body: Mapped[str] = mapped_column(Text, server_default="")
    prompt_version: Mapped[str] = mapped_column(Text, server_default="")
    model: Mapped[str] = mapped_column(Text, server_default="")
