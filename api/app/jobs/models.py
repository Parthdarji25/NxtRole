"""Jobs are shared by everyone, except those a person added by hand (D-028).

`added_by_user_id` decides which: empty means shared. The database enforces it, and what
belongs to a job (sightings, contact keys, trust checks) follows the job.
"""

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.matching.embed import DIMENSIONS
from app.sources.models import one_of

REMOTE_TYPES = ("onsite", "hybrid", "remote", "unknown")
CONTACT_KINDS = ("whatsapp", "phone", "email", "domain")
# The reasons behind "Not for me" (FR-048).
SKIP_REASONS = ("location", "pay", "company_type", "role_level", "notice_period", "other")
# What a search by words looks in; a title word counts for more (migration 0007).
SEARCH_TEXT = (
    "setweight(to_tsvector('english', title), 'A') || "
    "setweight(to_tsvector('english', description_text), 'B')"
)


class Job(Record, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(one_of("remote_type", REMOTE_TYPES), name="remote_type"),
        CheckConstraint("salary_min_inr <= salary_max_inr", name="salary_order"),
        CheckConstraint("experience_min <= experience_max", name="experience_order"),
        UniqueConstraint("source_id", "external_id", name="uq_jobs_source_id_external_id"),
        Index("ix_jobs_fingerprint", "fingerprint"),
        Index("ix_jobs_company_id_posted_at", "company_id", "posted_at"),
        Index(
            "ix_jobs_first_seen_at_open",
            "first_seen_at",
            postgresql_where=text("closed_at IS NULL"),
        ),
        Index("ix_jobs_added_by_user_id", "added_by_user_id"),
        Index("ix_jobs_search", "search", postgresql_using="gin"),
        Index(
            "ix_jobs_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    # The source that reported it first.
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id"))
    external_id: Mapped[str] = mapped_column(Text)
    # Empty: shared. Set: added by that person, and only they see it.
    added_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )

    title: Mapped[str] = mapped_column(Text)
    normalized_title: Mapped[str] = mapped_column(Text)
    # Plain text only, never HTML. Kept after the posting closes (FR-042).
    description_text: Mapped[str] = mapped_column(Text, server_default="")
    # A job added by hand may have no link.
    url: Mapped[str | None] = mapped_column(Text)
    apply_url: Mapped[str | None] = mapped_column(Text)

    location_raw: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    # "IN", or empty for remote work open to any country (D-006).
    country: Mapped[str | None] = mapped_column(Text)
    remote_type: Mapped[str] = mapped_column(Text, server_default="unknown")

    # The words as written; the numbers are empty when they cannot be read (FR-043).
    salary_text: Mapped[str | None] = mapped_column(Text)
    salary_min_inr: Mapped[int | None] = mapped_column(BigInteger)
    salary_max_inr: Mapped[int | None] = mapped_column(BigInteger)
    salary_currency: Mapped[str | None] = mapped_column(Text)
    experience_min: Mapped[int | None] = mapped_column(SmallInteger)
    experience_max: Mapped[int | None] = mapped_column(SmallInteger)
    notice_requirement: Mapped[str | None] = mapped_column(Text)

    # Empty when the source gives no date: never invented.
    posted_at: Mapped[datetime | None]
    first_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    closed_at: Mapped[datetime | None]
    # Checks of its board in a row that did not list it.
    missed_runs: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))

    # Changes when the posting's text changes.
    content_hash: Mapped[str] = mapped_column(Text)
    # The same company, title and city: the same job, wherever it was found.
    fingerprint: Mapped[str] = mapped_column(Text)
    repost_count: Mapped[int] = mapped_column(server_default=text("0"))

    # For search. Large, so they are read only by the queries that ask for them.
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(DIMENSIONS), deferred=True, deferred_raiseload=True
    )
    # The `content_hash` and the model the vector was made from.
    embedded_hash: Mapped[str | None] = mapped_column(Text)
    embedded_with: Mapped[str | None] = mapped_column(Text)
    search: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(SEARCH_TEXT, persisted=True),
        deferred=True,
        deferred_raiseload=True,
    )


class JobSighting(Record, Base):
    """The job seen on another source, or listed again under a new id (FR-044)."""

    __tablename__ = "job_sightings"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_job_sightings_source_id_external_id"),
        Index("ix_job_sightings_job_id", "job_id"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id"))
    external_id: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    seen_at: Mapped[datetime] = mapped_column(server_default=func.now())


class JobContactKey(Record, Base):
    """A contact found in a post, kept as a fingerprint so that posts sharing it can be
    hidden together (FR-057)."""

    __tablename__ = "job_contact_keys"
    __table_args__ = (
        CheckConstraint(one_of("kind", CONTACT_KINDS), name="kind"),
        UniqueConstraint(
            "job_id", "kind", "value_hash", name="uq_job_contact_keys_job_id_kind_value_hash"
        ),
        Index("ix_job_contact_keys_kind_value_hash", "kind", "value_hash"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    value_hash: Mapped[str] = mapped_column(Text)


class UserJobState(Base):
    """What one person did with one job."""

    __tablename__ = "user_job_states"
    __table_args__ = (CheckConstraint(one_of("skip_reason", SKIP_REASONS), name="skip_reason"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    seen_at: Mapped[datetime | None]
    saved: Mapped[bool] = mapped_column(server_default=text("false"))
    skipped: Mapped[bool] = mapped_column(server_default=text("false"))
    skip_reason: Mapped[str | None] = mapped_column(Text)
    hidden: Mapped[bool] = mapped_column(server_default=text("false"))
    # "you", "trust", or "rule:<id>" from Phase 7.
    hidden_by: Mapped[str | None] = mapped_column(Text)
    # "I know this company, keep it" (FR-058).
    kept_despite_risky: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default=text("1"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
