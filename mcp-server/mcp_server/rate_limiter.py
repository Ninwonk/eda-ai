from __future__ import annotations
import time
from dataclasses import dataclass, field


@dataclass
class TokenBucket:
    capacity: int
    refill_rate: float  # tokens per second
    tokens: float = 0.0
    last_refill: float = field(default_factory=time.monotonic)

    def consume(self) -> bool:
        """Returns True if request is allowed, False if rate limited."""
        now = time.monotonic()
        elapsed = now - self.last_refill
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_rate)
        self.last_refill = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False


class RateLimiter:
    def __init__(self, requests_per_minute: int = 60, burst_size: int = 10) -> None:
        self._rpm = requests_per_minute
        self._burst = burst_size
        self._buckets: dict[str, TokenBucket] = {}

    def check(self, client_id: str) -> bool:
        """Returns True if allowed, False if rate limited."""
        if client_id not in self._buckets:
            self._buckets[client_id] = TokenBucket(
                capacity=self._burst,
                refill_rate=self._rpm / 60.0,
                tokens=float(self._burst),
            )
        return self._buckets[client_id].consume()

    def reset(self, client_id: str) -> None:
        self._buckets.pop(client_id, None)
