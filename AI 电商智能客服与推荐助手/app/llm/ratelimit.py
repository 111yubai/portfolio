"""进程内滑动窗口限流（默认 30 次/分）。"""
from __future__ import annotations

import threading
import time


class RateLimiter:
    def __init__(self, limit: int = 30, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._hits: dict = {}
        self._lock = threading.Lock()

    def acquire(self, key: str = "default") -> bool:
        """尝试获取一次配额；超限返回 False。"""
        now = time.time()
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if now - t < self.window]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True
