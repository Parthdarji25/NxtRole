import uuid
from datetime import date

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record

OUTCOMES = ("waiting", "upcoming", "cleared", "rejected")


class InterviewLog(Record, Base):
    """One interview the owner wrote down."""

    __tablename__ = "interview_logs"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('waiting', 'upcoming', 'cleared', 'rejected')", name="outcome"
        ),
        Index("ix_interview_logs_user_id_held_on", "user_id", "held_on"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    company: Mapped[str] = mapped_column(Text, server_default="")
    role: Mapped[str] = mapped_column(Text, server_default="")
    held_on: Mapped[date]
    round: Mapped[str] = mapped_column(Text, server_default="")
    outcome: Mapped[str] = mapped_column(Text, server_default="")
    # What they said about the owner.
    feedback: Mapped[str] = mapped_column(Text, server_default="")
    removed: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default=text("1"))


class InterviewQuestion(Record, Base):
    __tablename__ = "interview_questions"
    __table_args__ = (Index("ix_interview_questions_log_id", "log_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    log_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("interview_logs.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(server_default=text("0"))
    question: Mapped[str] = mapped_column("text", Text, server_default="")
    # What the owner said. `better` and `improve` change only when they keep a suggestion
    # or write it themselves.
    answer: Mapped[str] = mapped_column(Text, server_default="")
    better: Mapped[str] = mapped_column(Text, server_default="")
    improve: Mapped[str] = mapped_column(Text, server_default="")
    topic: Mapped[str] = mapped_column(Text, server_default="")
    improved: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default=text("1"))


class CoachAdvice(Record, Base):
    """The coach's words for one week, written from numbers counted by code."""

    __tablename__ = "coach_advice"
    __table_args__ = (UniqueConstraint("user_id", "week", name="uq_coach_advice_user_id_week"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    week: Mapped[date]
    numbers_hash: Mapped[str] = mapped_column(Text)
    headline: Mapped[str] = mapped_column(Text, server_default="")
    advice: Mapped[str] = mapped_column(Text, server_default="")
    model: Mapped[str] = mapped_column(Text, server_default="")
