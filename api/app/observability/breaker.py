"""A circuit breaker: after several failures in a row, an outside service is left alone for
a while, so that its trouble does not slow NxtRole down. Kept in memory, per process."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class Breaker:
    threshold: int = 5
    cooldown_seconds: float = 120.0
    clock: Callable[[], float] = field(default=time.monotonic)
    failures: int = 0
    opened_at: float | None = None

    def allows(self) -> bool:
        """Whether to try. After the pause, one try is let through to see."""
        if self.opened_at is None:
            return True
        return self.clock() - self.opened_at >= self.cooldown_seconds

    def succeeded(self) -> None:
        self.failures, self.opened_at = 0, None

    def failed(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = self.clock()
