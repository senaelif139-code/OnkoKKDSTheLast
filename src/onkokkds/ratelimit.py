"""Kayan pencere hız sınırlayıcı. Tek süreçli prototip için bellekte çalışır."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

_SWEEP_THRESHOLD = 5000


class RateLimiter:
    def __init__(
        self,
        max_hits: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_hits < 1 or window_seconds <= 0:
            raise ValueError("max_hits en az 1, window_seconds 0'dan büyük olmalı")
        self._max_hits = max_hits
        self._window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        """İstek izinliyse True döner ve sayar. Pencere içindeki limit dolduysa False döner."""
        now = self._clock()
        with self._lock:
            if len(self._hits) > _SWEEP_THRESHOLD:
                self._sweep(now)
            queue = self._hits.setdefault(key, deque())
            self._prune(queue, now)
            if len(queue) >= self._max_hits:
                return False
            queue.append(now)
            return True

    def _prune(self, queue: deque[float], now: float) -> None:
        cutoff = now - self._window
        while queue and queue[0] <= cutoff:
            queue.popleft()

    def _sweep(self, now: float) -> None:
        for key in list(self._hits):
            queue = self._hits[key]
            self._prune(queue, now)
            if not queue:
                del self._hits[key]
