"""A tiny in-memory TTL cache used for the cache-aside pattern on the feed.

Each Function App instance keeps its own copy, so the cache is not shared
between instances. That is acceptable for a feed that may be a few seconds
stale, and is discussed as a limitation (a shared cache such as Azure Cache
for Redis would be the next step).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any


class TTLCache:
    def __init__(self, ttl_seconds: float, clock: Callable[[], float] = time.monotonic, max_items: int = 256):
        self.ttl = ttl_seconds
        self._clock = clock
        self._max = max_items
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: Any) -> Any | None:
        if self.ttl <= 0:
            return None
        with self._lock:
            entry = self._data.get(key)
            if entry and entry[0] > self._clock():
                self.hits += 1
                return entry[1]
            self._data.pop(key, None)
            self.misses += 1
            return None

    def set(self, key: Any, value: Any) -> None:
        if self.ttl <= 0:
            return
        with self._lock:
            if len(self._data) >= self._max:
                self._data.clear()
            self._data[key] = (self._clock() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
