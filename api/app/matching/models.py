import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record
from app.matching.embed import DIMENSIONS


class ProfileEmbedding(Base):
    """The vector of one approved profile version. Private to its owner."""

    __tablename__ = "profile_embeddings"
    __table_args__ = (Index("ix_profile_embeddings_user_id", "user_id"),)

    profile_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profile_versions.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    embedding: Mapped[list[float]] = mapped_column(Vector(DIMENSIONS))
    # The model and the way the text was built.
    embedded_with: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class JobScore(Record, Base):
    """One job scored for one profile version with one prompt. `score` is empty while the
    score is still waiting ("AI score pending")."""

    __tablename__ = "job_scores"
    __table_args__ = (
        CheckConstraint("score_a BETWEEN 0 AND 100", name="score_a"),
        CheckConstraint("score_b BETWEEN 0 AND 100", name="score_b"),
        CheckConstraint("score BETWEEN 0 AND 100", name="score"),
        UniqueConstraint(
            "user_id",
            "job_id",
            "profile_version_id",
            "prompt_version",
            name="uq_job_scores_user_id_job_id_profile_version_id_prompt_version",
        ),
        Index("ix_job_scores_user_id_score", "user_id", "score"),
        Index("ix_job_scores_job_id", "job_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    profile_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profile_versions.id", ondelete="CASCADE")
    )
    prompt_version: Mapped[str] = mapped_column(Text)
    # What the score was made from: the job's words and what the owner wants. A change of
    # either means scoring again.
    input_hash: Mapped[str] = mapped_column(Text)
    # The models of the two passes.
    model: Mapped[str] = mapped_column(Text, server_default="")
    score_a: Mapped[int | None] = mapped_column(SmallInteger)
    score_b: Mapped[int | None] = mapped_column(SmallInteger)
    score: Mapped[int | None] = mapped_column(SmallInteger)
    unsure: Mapped[bool] = mapped_column(server_default=text("false"))
    # [{kind: good|gap, point, quote}], each quote checked against the post.
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'"))
    missing_skills: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    # Scored although a rule hides the job (D-060).
    outside_rules: Mapped[bool] = mapped_column(server_default=text("false"))
    scored_at: Mapped[datetime | None]


class EvalLabel(Record, Base):
    """The owner's own judgement of a job: the test of the scoring (FR-069)."""

    __tablename__ = "eval_labels"
    __table_args__ = (
        CheckConstraint("label IN ('good', 'not_for_me')", name="label"),
        UniqueConstraint("user_id", "job_id", name="uq_eval_labels_user_id_job_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(Text)


class EvalRun(Record, Base):
    """One run of an AI test and how it went."""

    __tablename__ = "eval_runs"
    __table_args__ = (
        Index("ix_eval_runs_user_id_kind_created_at", "user_id", "kind", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    # Labelled jobs compared, and how many agreed.
    compared: Mapped[int]
    agreed: Mapped[int]
    # Empty while there are too few labels to say.
    passed: Mapped[bool | None]
    prompt_version: Mapped[str] = mapped_column(Text)
