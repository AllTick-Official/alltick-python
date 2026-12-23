"""Process-local rate limiters with no background timers."""

from __future__ import annotations

import hashlib
import threading
import time
from collections.abc import Callable
from typing import ClassVar

from .errors import LocalRateLimitError


class RateLimiter:
    _global_lock: ClassVar[threading.Lock] = threading.Lock()
    _global_last: ClassVar[dict[tuple[str, str], float]] = {}

    def __init__(self, pace_seconds: float = 1.1, *, allow_unsafe_pace: bool = False) -> None:
        if pace_seconds < 0 or (pace_seconds < 1.1 and not allow_unsafe_pace):
            raise ValueError("pace_seconds must be >= 1.1 unless allow_unsafe_pace=True")
        self.pace_seconds = pace_seconds
        self.allow_unsafe_pace = allow_unsafe_pace

    @staticmethod
    def key(secret: str) -> str:
        return hashlib.sha256(secret.encode("utf-8")).hexdigest()

    def _remaining(self, key: tuple[str, str], delay: float) -> float:
        with self._global_lock:
            now = time.monotonic()
            last = self._global_last.get(key)
            if last is None:
                self._global_last[key] = now
                return 0.0
            remaining = delay - (now - last)
            if remaining <= 0:
                self._global_last[key] = now
                return 0.0
            return remaining

    def reserve(
        self, secret: str, *, kind: str = "rest", wait: bool = True, delay: float | None = None
    ) -> None:
        interval = self.pace_seconds if delay is None else delay
        token = (self.key(secret), kind)
        while True:
            remaining = self._remaining(token, interval)
            if remaining <= 0:
                return
            if not wait:
                raise LocalRateLimitError(remaining)
            time.sleep(remaining)

    def reserve_halts(self, secret: str, *, wait: bool = False) -> None:
        self.reserve(secret, kind="halts", wait=wait, delay=60.0)

    def reserve_ws(self, secret: str, gateway: str) -> None:
        self.reserve(secret, kind=f"ws:{gateway}", wait=True, delay=3.0)


class SharedRateLimiter(RateLimiter):
    """Alias documenting that clients share the same process-local limiter."""


def with_retry_after(fn: Callable[[], object], retry_after: float | None) -> object:
    if retry_after:
        time.sleep(retry_after)
    return fn()
