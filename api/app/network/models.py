import uuid
from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class Contact(Record, Base):
    """A person from the owner's LinkedIn export. There is no email column (FR-171), and
    nothing here is ever sent to an AI (FR-177)."""

    __tablename__ = "contacts"
    __table_args__ = (Index("ix_contacts_user_id_company_key", "user_id", "company_key"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    full_name: Mapped[str] = mapped_column(Text)
    first_name: Mapped[str] = mapped_column(Text, server_default="")
    company_name: Mapped[str] = mapped_column(Text, server_default="")
    company_key: Mapped[str] = mapped_column(Text, server_default="")
    title: Mapped[str] = mapped_column(Text, server_default="")
    connected_on: Mapped[date | None]
    profile_url: Mapped[str] = mapped_column(Text, server_default="")
    asked_at: Mapped[datetime | None]
    asked_note: Mapped[str] = mapped_column(Text, server_default="")
    draft: Mapped[str] = mapped_column(Text, server_default="")
    draft_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL")
    )
    version: Mapped[int] = mapped_column(server_default=text("1"))
