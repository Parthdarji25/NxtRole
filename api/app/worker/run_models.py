import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class AgentRun(Record, Base):
    """One scheduled run or agent, for one person: what it did and how it ended."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint("kind IN ('morning', 'radar', 'pack', 'research')", name="kind"),
        CheckConstraint(
            "status IN ('running', 'done', 'failed', 'queued', 'waiting_approval', 'cancelled')",
            name="status",
        ),
        Index("ix_agent_runs_user_id_created_at", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="running")
    finished_at: Mapped[datetime | None]
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Plain words about what stopped it, never personal text.
    problem: Mapped[str | None] = mapped_column(Text)
    # For agents: what was asked, the tools used in order, and the AI tokens spent.
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    tokens: Mapped[int] = mapped_column(server_default=text("0"))
    claimed_at: Mapped[datetime | None]
