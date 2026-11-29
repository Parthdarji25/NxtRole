"""Which model does which job (D-053)."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from app.config import Settings


class Role(StrEnum):
    # The large model that does the careful work.
    MAIN = "main"
    # A smaller model for light work, and the first backup.
    SMALL = "small"
    # A different family of model that checks another model's work.
    JUDGE = "judge"
    # A second opinion on a score: the judge, or else the main model again. The small model
    # is not used: in a real run it scored far higher than the others (D-061).
    SECOND = "second"
    # Choosing the next step in a chat: the small model, or else the main one.
    ROUTER = "router"


# The roles with a model of their own; "second" only chooses between them.
OWN_MODEL_ROLES = (Role.MAIN, Role.SMALL, Role.JUDGE)

Effort = Literal["low", "medium", "high"]


@dataclass(frozen=True)
class Purpose:
    """What a call is for. It decides the model, how it answers and what it may be sent."""

    name: str
    role: Role
    # True when the text comes from the owner's life: identity is removed, and Zero Data
    # Retention must be confirmed.
    personal: bool
    max_output_tokens: int
    # 0 is steady and repeatable; higher is more varied.
    temperature: float = 0.2
    # How long a gpt-oss model thinks before answering. Thinking uses tokens.
    reasoning_effort: Effort = "high"


# Copying facts and their quotes needs little thought, and the free limit per minute must
# hold both the resume and the answer.
PROFILE_EXTRACT = Purpose(
    name="profile_extract",
    role=Role.MAIN,
    personal=True,
    max_output_tokens=4_500,
    reasoning_effort="low",
)


# Job posts are public, with contacts removed first: nothing about the owner is sent.
TRUST_DESCRIPTION = Purpose(
    name="trust_description",
    role=Role.SMALL,
    personal=False,
    max_output_tokens=600,
    reasoning_effort="low",
)


# The owner's facts against a job. Two passes, by different models when possible (D-033).
JOB_SCORE_A = Purpose(
    name="job_score",
    role=Role.MAIN,
    personal=True,
    max_output_tokens=1_500,
    reasoning_effort="low",
)
JOB_SCORE_B = Purpose(
    name="job_score",
    role=Role.SECOND,
    personal=True,
    max_output_tokens=1_500,
    reasoning_effort="low",
)


# Short messages and answers written from the owner's own records.
FOLLOW_UP = Purpose(
    name="follow_up",
    role=Role.SMALL,
    personal=True,
    max_output_tokens=700,
    temperature=0.4,
    reasoning_effort="low",
)
OFFER_CLAUSES = Purpose(
    name="offer_clauses",
    role=Role.MAIN,
    personal=True,
    max_output_tokens=2_500,
    reasoning_effort="low",
)
INTERVIEW_ANSWERS = Purpose(
    name="interview_answers",
    role=Role.MAIN,
    personal=True,
    max_output_tokens=3_000,
    reasoning_effort="low",
)
COACH_WORDS = Purpose(
    name="coach_words",
    role=Role.SMALL,
    personal=True,
    max_output_tokens=500,
    reasoning_effort="low",
)


# Public pages only: nothing about the owner.
COMPANY_SUMMARY = Purpose(
    name="company_summary",
    role=Role.SMALL,
    personal=False,
    max_output_tokens=900,
    reasoning_effort="low",
)
PACK_WRITE = Purpose(
    name="pack_write",
    role=Role.MAIN,
    personal=True,
    max_output_tokens=2_500,
    temperature=0.4,
    reasoning_effort="low",
)
# A different family of model checks every claim (D-012).
PACK_JUDGE = Purpose(
    name="pack_judge",
    role=Role.JUDGE,
    personal=True,
    max_output_tokens=1_500,
    temperature=0.0,
    reasoning_effort="low",
)
DRAFT = Purpose(
    name="draft",
    role=Role.SMALL,
    personal=True,
    max_output_tokens=1_000,
    temperature=0.4,
    reasoning_effort="low",
)
PREDICT_QUESTIONS = Purpose(
    name="predict_questions",
    role=Role.MAIN,
    personal=True,
    max_output_tokens=1_500,
    reasoning_effort="low",
)
MOCK_FEEDBACK = Purpose(
    name="mock_feedback",
    role=Role.MAIN,
    personal=True,
    max_output_tokens=900,
    reasoning_effort="low",
)
RESUME_REVIEW = Purpose(
    name="resume_review",
    role=Role.JUDGE,
    personal=True,
    max_output_tokens=1_200,
    reasoning_effort="low",
)


# Ask NxtRole: choosing the next tool is light work; the answer is written with care.
ASK_PLAN = Purpose(
    name="ask_plan",
    role=Role.ROUTER,
    personal=True,
    max_output_tokens=500,
    temperature=0.0,
    reasoning_effort="low",
)
ASK_ANSWER = Purpose(
    name="ask_answer",
    role=Role.MAIN,
    personal=True,
    max_output_tokens=900,
    temperature=0.3,
    reasoning_effort="low",
)
ASK_SUMMARY = Purpose(
    name="ask_summary",
    role=Role.SMALL,
    personal=True,
    max_output_tokens=300,
    reasoning_effort="low",
)


# A referral message. The contact's name is never part of it (FR-177).
REFERRAL = Purpose(
    name="referral",
    role=Role.SMALL,
    personal=True,
    max_output_tokens=500,
    temperature=0.4,
    reasoning_effort="low",
)


def chain(settings: Settings, role: Role) -> list[str]:
    """The models to try, in order."""
    names = {
        Role.MAIN: [settings.ai_main_model, settings.ai_small_model],
        Role.SMALL: [settings.ai_small_model],
        Role.JUDGE: [settings.ai_judge_model, settings.ai_small_model],
        Role.SECOND: [settings.ai_judge_model, settings.ai_main_model],
        Role.ROUTER: [settings.ai_small_model, settings.ai_main_model],
    }[role]
    return list(dict.fromkeys(names))
