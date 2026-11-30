"""Sliding-window rate limiter for auth/unlock endpoints keyed on IP + user/email (SEC-31)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window failure limiter keyed on both client IP and user/email."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 900) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._events[key]
        cutoff = now - self.window_seconds
        while q and q[0] <= cutoff:
            q.popleft()
        return q

    def check_limited(self, client_ip: str, identifier: str) -> int | None:
        """Return Retry-After seconds if either IP or identifier is rate-limited, else None."""
        now = time.monotonic()
        keys = [f"ip:{client_ip}", f"id:{identifier.strip().lower()}"]
        with self._lock:
            for k in keys:
                q = self._prune(k, now)
                if len(q) >= self.max_attempts:
                    retry_after = max(1, int(self.window_seconds - (now - q[0])) + 1)
                    return retry_after
        return None

    def record_failure(self, client_ip: str, identifier: str) -> None:
        now = time.monotonic()
        keys = [f"ip:{client_ip}", f"id:{identifier.strip().lower()}"]
        with self._lock:
            for k in keys:
                q = self._prune(k, now)
                q.append(now)

    def record_success(self, client_ip: str, identifier: str) -> None:
        keys = [f"ip:{client_ip}", f"id:{identifier.strip().lower()}"]
        with self._lock:
            for k in keys:
                self._events.pop(k, None)
