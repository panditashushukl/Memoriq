"""In-memory sliding-window rate limiter keyed by scope + IP / identifier."""

from __future__ import annotations

import asyncio
import time
from collections import deque

from app.core.errors import RateLimitError


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def hit(
        self,
        key: str,
        *,
        max_requests: int,
        window_seconds: float = 60.0,
        message: str = "Too many attempts. Please wait a minute and try again.",
    ) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        async with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                raise RateLimitError(
                    message=message,
                    code="RATE_LIMITED",
                    details={"retry_after_seconds": retry_after},
                )
            bucket.append(now)

            # Opportunistic cleanup to keep memory bounded
            if len(self._buckets) > 4096:
                stale = [k for k, q in self._buckets.items() if not q or q[-1] <= cutoff]
                for k in stale[:512]:
                    self._buckets.pop(k, None)

    async def reset(self) -> None:
        async with self._lock:
            self._buckets.clear()


auth_rate_limiter = SlidingWindowRateLimiter()
