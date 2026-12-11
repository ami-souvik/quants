from __future__ import annotations

import time
from typing import Any


class Cache:
    """Simple in-memory TTL cache (replaces Redis for serverless/CI runs)."""

    def __init__(self, ttl: int = 60 * 60 * 24):
        self.ttl = ttl
        self._store: dict[str, tuple[float, Any]] = {}

    def _get(self, key: str) -> Any | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        return value

    def _set(self, key: str, value: Any) -> None:
        self._store[key] = (time.monotonic() + self.ttl, value)
