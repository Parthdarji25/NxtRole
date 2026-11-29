import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.sources.models import one_of

# The job boards NxtRole can read.
FEED_KINDS = ("greenhouse", "lever", "ashby")


class Company(Record, Base):
    """A company, shared by everyone. Its job board and how the last check of it went."""

    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(one_of("feed_kind", FEED_KINDS), name="feed_kind"),
        CheckConstraint("(feed_kind IS NULL) = (feed_token IS NULL)", name="feed"),
        Index(
            "uq_companies_feed_kind_feed_token",
            "feed_kind",
            "feed_token",
            unique=True,
            postgresql_where=text("feed_kind IS NOT NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(Text)
    # Lower case without punctuation or "Pvt Ltd", so one company has one row.
    normalized_name: Mapped[str] = mapped_column(Text, unique=True)
    domain: Mapped[str | None] = mapped_column(Text)
    careers_url: Mapped[str | None] = mapped_column(Text)
    # Both empty: "No public feed".
    feed_kind: Mapped[str | None] = mapped_column(Text)
    feed_token: Mapped[str | None] = mapped_column(Text)
    feed_checked_at: Mapped[datetime | None]
    # A short reason the last check failed; empty when it worked.
    feed_error: Mapped[str | None] = mapped_column(Text)
    # Jobs the board listed at the last good check.
    open_jobs: Mapped[int | None]
    # The newest hiring signal seen by the daily radar (FR-034). Public information only.
    signal_kind: Mapped[str | None] = mapped_column(Text)
    signal_title: Mapped[str | None] = mapped_column(Text)
    signal_url: Mapped[str | None] = mapped_column(Text)
    signal_on: Mapped[date | None]
    signals_checked_at: Mapped[datetime | None]
    # A hash of the careers page's words, so that a change is noticed.
    careers_hash: Mapped[str | None] = mapped_column(Text)


class CompanyWatch(Record, Base):
    """A company one person watches."""

    __tablename__ = "company_watches"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", name="uq_company_watches_user_id_company_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    alerts_on: Mapped[bool] = mapped_column(server_default=text("true"))
    paused: Mapped[bool] = mapped_column(server_default=text("false"))
