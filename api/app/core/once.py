"""A route that must not act twice runs through here: with an `Idempotency-Key`, a repeat of
the same request gets the first answer (E-34)."""

from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel

from app.core.deps import SignedInUser
from app.core.idempotency import run_once


async def once[Answer: BaseModel](
    current: SignedInUser,
    key: str | None,
    request: dict[str, Any],
    answer: type[Answer],
    action: Callable[[], Awaitable[Answer]],
) -> Answer:
    if key is None:
        return await action()

    async def run() -> tuple[int, dict[str, Any]]:
        return 200, (await action()).model_dump(mode="json")

    stored = await run_once(current.db, current.user.id, key, request, run)
    return answer.model_validate(stored.body)
