import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class NewMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Question


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title


class Decide(BaseModel):
    """The owner's answer to a suggested change, with the words they edited."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    value: Annotated[str, Field(max_length=2_000)] | None = None
    date: Annotated[str, Field(max_length=10)] | None = None
    time: Annotated[str, Field(max_length=20)] | None = None


class ChatOut(BaseModel):
    id: uuid.UUID
    title: str
    last_used_at: datetime


class Chats(BaseModel):
    chats: list[ChatOut]
    # False until the Groq key and Zero Data Retention are set.
    can_answer: bool
    tools: list[str]


class Step(BaseModel):
    tool: str
    label: str
    ok: bool


class SourceOut(BaseModel):
    ref: str
    title: str
    href: str
    quote: str


class Card(BaseModel):
    """A suggested change and what became of it."""

    status: Literal["pending", "approved", "rejected", "stale"]
    change: str
    title: str
    lines: list[str]
    # What the owner may edit before approving.
    value: str
    date: str
    time: str
    # Set once approved, for Undo.
    event_id: uuid.UUID | None


class Message(BaseModel):
    id: uuid.UUID
    role: Literal["user", "assistant"]
    text: str
    status: Literal["writing", "done", "stopped", "failed"]
    steps: list[Step]
    sources: list[SourceOut]
    card: Card | None
    problem: str
    created_at: datetime


class ChatDetail(BaseModel):
    chat: ChatOut
    messages: list[Message]


class Made(BaseModel):
    chat_id: uuid.UUID


class Decided(BaseModel):
    event_id: uuid.UUID | None
    message: Message


def dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")
