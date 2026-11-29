"""A stand-in AI provider for tests. Test code only."""

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

from app.ai.transport import ChatReply, ChatRequest, StreamPart, TransportError

Step = TransportError | str | dict[str, Any]


class FakeTransport:
    """Answers each request with the next step: an error to raise, or an answer to return.
    Remembers what it was sent."""

    def __init__(self, *steps: Step) -> None:
        self.steps: list[Step] = list(steps)
        self.sent: list[ChatRequest] = []

    async def complete(self, request: ChatRequest) -> ChatReply:
        self.sent.append(request)
        if not self.steps:
            raise AssertionError("the AI was called more often than the test expected")
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        if isinstance(step, TransportError):
            raise step
        content = step if isinstance(step, str) else json.dumps(step)
        return ChatReply(content=content, tokens_in=100, tokens_out=50)

    async def stream(self, request: ChatRequest) -> AsyncIterator[StreamPart]:
        """The same answer, a few characters at a time, as a provider streams it."""
        reply = await self.complete(request)
        for start in range(0, len(reply.content), 7):
            yield StreamPart(text=reply.content[start : start + 7])
        yield StreamPart(tokens_in=reply.tokens_in, tokens_out=reply.tokens_out)

    def models(self) -> Sequence[str]:
        return [request.model for request in self.sent]

    def everything_sent(self) -> str:
        return "\n".join(request.system + request.user for request in self.sent)


class ByPrompt(FakeTransport):
    """Answers by the name of the prompt: `answers["pack_write"]` is a step, or a list of
    steps taken in turn (the last one repeats)."""

    def __init__(self, **answers: Step | list[Step]) -> None:
        super().__init__()
        self.answers: dict[str, list[Step]] = {
            name: list(value) if isinstance(value, list) else [value]
            for name, value in answers.items()
        }

    async def complete(self, request: ChatRequest) -> ChatReply:
        name = request.prompt.split("@")[0]
        steps = self.answers.get(name)
        if not steps:
            raise AssertionError(f"no answer prepared for {name}")
        self.sent.append(request)
        step = steps.pop(0) if len(steps) > 1 else steps[0]
        if isinstance(step, TransportError):
            raise step
        content = step if isinstance(step, str) else json.dumps(step)
        return ChatReply(content=content, tokens_in=100, tokens_out=50)

    def asked(self, name: str) -> list[ChatRequest]:
        return [r for r in self.sent if r.prompt.split("@")[0] == name]


def _fact(
    kind: str, value: str, quote: str, company: str | None = None, dates: str | None = None
) -> dict[str, Any]:
    return {"kind": kind, "value": value, "company": company, "dates": dates, "quote": quote}


_SKILLS = (
    "JavaScript, TypeScript, React, Next.js, Redux, Tailwind CSS, Jest, Playwright, Git, Figma"
)
# What a model might answer about the synthetic resume. The last skill is not in it, so the
# quote check must leave it out.
SYNTHETIC_ANSWER = {
    "facts": [
        _fact(
            "experience_years",
            "4",
            "Frontend developer with 4 years of experience building dashboards",
        ),
        _fact(
            "role",
            "Frontend Developer",
            "Frontend Developer, Lantern Works Studio, Jan 2024 - Present",
            "Lantern Works Studio",
            "Jan 2024 - Present",
        ),
        _fact("skill", "React", _SKILLS),
        _fact("skill", "TypeScript", _SKILLS),
        _fact("skill", "Git", _SKILLS),
        _fact(
            "education",
            "B.E. in Computer Engineering",
            "B.E. in Computer Engineering, Deccan Hills College of Engineering, 2017 - 2021",
        ),
        _fact("skill", "Kubernetes", "Kubernetes, Docker"),
    ]
}
