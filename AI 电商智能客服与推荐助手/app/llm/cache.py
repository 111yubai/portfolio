"""进程内 TTL 缓存（默认 300 秒）。"""
from __future__ import annotations

import time
from typing import Any, Optional


class TTLCache:
    def __init__(self, ttl: float = 300.0):
        self.ttl = ttl
        self._data: dict = {}

    def get(self, key) -> Optional[Any]:
        item = self._data.get(key)
        if item is None:
            return None
        value, expires_at = item
        if time.time() > expires_at:
            del self._data[key]
            return None
        return value

    def set(self, key, value) -> None:
        self._data[key] = (value, time.time() + self.ttl)

    def clear(self) -> None:
        self._data.clear()

    def __len__(self) -> int:
        return len(self._data)
