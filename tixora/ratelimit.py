"""Small in-memory sliding-window rate limiter.

Used to stop button, modal and command spam. State lives only in memory, which
is fine: a restart simply resets everyone's cooldown.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Hashable


class RateLimiter:
    def __init__(self, prune_threshold: int = 2000) -> None:
        self._entries: dict[Hashable, tuple[float, deque[float]]] = {}
        self._prune_threshold = prune_threshold

    def hit(self, key: Hashable, *, per: float, limit: int = 1) -> float:
        """Record an attempt for *key*.

        Returns 0.0 if it is allowed, otherwise the number of seconds to wait.
        A refused attempt is not recorded, so spamming never extends the wait.
        """
        now = time.monotonic()
        entry = self._entries.get(key)
        if entry is None:
            entry = self._entries[key] = (per, deque())
        _, stamps = entry
        while stamps and now - stamps[0] >= per:
            stamps.popleft()
        if len(stamps) >= limit:
            return max(per - (now - stamps[0]), 0.001)
        stamps.append(now)
        if len(self._entries) > self._prune_threshold:
            self._prune(now)
        return 0.0

    def _prune(self, now: float) -> None:
        stale = [
            key
            for key, (window, stamps) in self._entries.items()
            if not stamps or now - stamps[-1] >= window
        ]
        for key in stale:
            del self._entries[key]