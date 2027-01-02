from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from app.core.errors import RateLimitError


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


class AsyncTokenBucketLimiter:
    """Per-user in-memory token bucket protecting free-tier AI RPM quotas."""

    def __init__(self, requests_per_minute: int = 12) -> None:
        self.capacity = max(1.0, float(requests_per_minute))
        self.refill_rate = self.capacity / 60.0  # tokens per second
        self._buckets: dict[str, _Bucket] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, user_key: str, cost: float = 1.0) -> None:
        async with self._lock:
            now = time.monotonic()
            bucket = self._buckets.get(user_key)
            if bucket is None:
                bucket = _Bucket(tokens=self.capacity, last_refill=now)
                self._buckets[user_key] = bucket
            else:
                elapsed = max(0.0, now - bucket.last_refill)
                bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.refill_rate)
                bucket.last_refill = now

            if bucket.tokens < cost:
                needed = cost - bucket.tokens
                retry_after = max(1, int((needed / self.refill_rate) + 0.99))
                raise RateLimitError(
                    message=f"AI rate limit reached. Please retry in {retry_after}s.",
                    code="429_RATE_LIMITED",
                    details={"retry_after_seconds": retry_after},
                )
            bucket.tokens -= cost

    def reset(self) -> None:
        self._buckets.clear()
