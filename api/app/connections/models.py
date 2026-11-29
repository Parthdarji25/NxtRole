import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class McpToken(Record, Base):
    """A key another AI app uses to read NxtRole. Only its hash is kept (D-035)."""

    __tablename__ = "mcp_tokens"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_mcp_tokens_token_hash"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    # The first characters, shown in the list so that tokens can be told apart.
    prefix: Mapped[str] = mapped_column(Text)
    token_hash: Mapped[str] = mapped_column(Text)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class McpCall(Record, Base):
    """That a tool was used: never what it was asked or what it answered."""

    __tablename__ = "mcp_calls"
    __table_args__ = (
        CheckConstraint("status IN ('ok', 'denied', 'error')", name="status"),
        Index("ix_mcp_calls_user_id_created_at", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mcp_tokens.id", ondelete="CASCADE"))
    tool: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(server_default=text("0"))
