import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class OfferLetter(Record, Base):
    """What was read in an offer letter. Only the words with identity removed are kept."""

    __tablename__ = "offer_letters"
    __table_args__ = (CheckConstraint("status IN ('done', 'waiting')", name="status"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), unique=True
    )
    redacted_text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    # [{name, tag: ask_hr|good_to_know, quote, plain}], each quote checked against the letter.
    clauses: Mapped[list[dict[str, str]]] = mapped_column(JSONB, server_default=text("'[]'"))
    questions: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    prompt_version: Mapped[str] = mapped_column(Text, server_default="")
    model: Mapped[str] = mapped_column(Text, server_default="")
