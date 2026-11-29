import uuid
from datetime import date

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class Task(Record, Base):
    """Something the owner put on their own list, from the coach or the learning plan."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("kind IN ('coach', 'learn')", name="kind"),
        UniqueConstraint("user_id", "key", name="uq_tasks_user_id_key"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, server_default="")
    due_on: Mapped[date | None]
    done: Mapped[bool] = mapped_column(server_default=text("false"))
    removed: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default=text("1"))
