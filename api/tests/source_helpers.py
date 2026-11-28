"""Recorded job board answers and a stand-in source client. Test code only."""

import json
from typing import Any

from tests.record_sources import RECORDINGS


def recorded(kind: str, board: str) -> Any:
    """The newest recording of this board."""
    path = sorted(RECORDINGS.glob(f"{kind}_*_{board}.json"))[-1]
    return json.loads(path.read_text(encoding="utf-8"))


class Answers:
    """Gives each request the next answer; an exception is raised. The last one repeats."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.urls: list[str] = []

    async def get_json(self, url: str) -> Any:
        self.urls.append(url)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer
