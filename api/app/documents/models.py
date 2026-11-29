import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record

KINDS = (
    "pack",
    "resume",
    "cover_letter",
    "referral",
    "recruiter_reply",
    "manager_note",
    "negotiation",
    # Saved by another AI app through MCP, for the owner to read (FR-180).
    "note",
)


class Document(Record, Base):
    """Something NxtRole wrote for the owner to review. Nothing is ever sent from here."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('pack', 'resume', 'cover_letter', 'referral', 'recruiter_reply', "
            "'manager_note', 'negotiation', 'note')",
            name="kind",
        ),
        CheckConstraint(
            "status IN ('making', 'draft', 'approved', 'sent', 'failed')", name="status"
        ),
        CheckConstraint("tone IN ('warm', 'formal', 'brief')", name="tone"),
        Index("ix_documents_user_id_status", "user_id", "status"),
        Index(
            "uq_documents_pack",
            "user_id",
            "job_id",
            unique=True,
            postgresql_where=text("kind = 'pack' AND NOT removed AND status <> 'failed'"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(Text, server_default="")
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    tone: Mapped[str] = mapped_column(Text, server_default="warm")
    # The number of the version shown now.
    current: Mapped[int] = mapped_column(server_default=text("1"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL")
    )
    removed: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default=text("1"))


class DocumentVersion(Record, Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "number", name="uq_document_versions_document_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    number: Mapped[int]
    body: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    checks: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # "ai" or "you".
    made_by: Mapped[str] = mapped_column(Text, server_default="you")
    model: Mapped[str] = mapped_column(Text, server_default="")
