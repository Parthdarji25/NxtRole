"""One scheduled run at a time, using a key in Redis that expires by itself (E-21)."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.asyncio import Redis

KEY = "lock:scheduled-run"
# Longer than any run; a dead run's lock frees itself after this.
LOCK_SECONDS = 45 * 60
# Removes the key only if it still holds our value: never another run's lock.
RELEASE = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) else return 0 end"
)


@asynccontextmanager
async def run_lock(redis: Redis, key: str = KEY) -> AsyncIterator[bool]:
    """True while we hold the lock; False when another run holds it. A Redis that cannot be
    reached raises: a run that cannot know whether it is alone does not start."""
    mine = secrets.token_hex(16)
    held = bool(await redis.set(key, mine, nx=True, ex=LOCK_SECONDS))
    try:
        yield held
    finally:
        if held:
            await redis.eval(RELEASE, 1, key, mine)
