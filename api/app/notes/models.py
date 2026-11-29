import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.matching.embed import DIMENSIONS


class NoteChunk(Record, Base):
    """A piece of something the owner wrote, kept for searching. It is rebuilt from the
    notes whenever they change; the notes themselves live on their records."""

    __tablename__ = "note_chunks"
    __table_args__ = (
        CheckConstraint("source_kind IN ('card', 'interview')", name="source_kind"),
        UniqueConstraint(
            "user_id", "source_kind", "source_id", "position", name="uq_note_chunks_user_id"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source_kind: Mapped[str] = mapped_column(Text)
    source_id: Mapped[uuid.UUID]
    position: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(DIMENSIONS), deferred=True, deferred_raiseload=True
    )
    embedded_with: Mapped[str | None] = mapped_column(Text)
