"""请求网关：白名单跳过 → 认证（复用模板 10）→ 令牌桶限流 → 路由。

- 认证复用 ``app.api.security.decode_token``（模板 10），不重复实现；
- 限流用令牌桶（rate 每秒补 token、burst 桶容量），按「端点类别 + 用户」设不同阈值；
- 错误格式对齐模板 8：401 ``{detail, error_code}``、429 ``{error, message}``。
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from .api.security import decode_token  # 模板 10：复用，不重复实现

# 白名单路径（跳过认证）：登录、注册、探活
WHITELIST_PATHS = ("/auth/login", "/auth/register", "/health")

# AI 调用端点（限流更严）
AI_PATHS = ("/chat", "/recommend", "/vision/upload")

# 限流阈值：rate=每秒补 token，burst=桶容量
DEFAULT_RATE_LIMITS = {
    "ai": {"rate": 10.0, "burst": 20},
    "read": {"rate": 100.0, "burst": 100},
}

AUTH_REQUIRED = "AUTHENTICATION_REQUIRED"


@dataclass
class Request:
    path: str
    headers: dict = field(default_factory=dict)
    user: Optional[dict] = None


def classify(path: str) -> str:
    """端点类别：ai（10/s 桶 20）或 read（100/s）。"""
    return "ai" if path in AI_PATHS else "read"


class TokenBucket:
    """令牌桶：rate 每秒补 token，burst 桶容量，容量用尽则拒绝。"""

    def __init__(self, rate: float, burst: int):
        self.rate = rate
        self.burst = burst
        self.tokens = float(burst)  # 初始满桶
        self.last = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self, n: int = 1) -> bool:
        with self._lock:
            now = time.monotonic()
            self.tokens = min(self.burst, self.tokens + (now - self.last) * self.rate)
            self.last = now
            if self.tokens >= n:
                self.tokens -= n
                return True
            return False


class RateLimiter:
    """按「端点类别 + 用户」设不同阈值的令牌桶限流器。"""

    def __init__(self, limits: Optional[dict] = None):
        self.limits = limits or DEFAULT_RATE_LIMITS
        self._buckets: dict = {}
        self._lock = threading.Lock()

    def acquire(self, category: str, identity: str) -> bool:
        cfg = self.limits.get(category, self.limits["read"])
        key = f"{category}:{identity}"
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None or (bucket.rate, bucket.burst) != (cfg["rate"], cfg["burst"]):
                bucket = TokenBucket(cfg["rate"], cfg["burst"])
                self._buckets[key] = bucket
        return bucket.acquire()


def _default_verify(token: str) -> Optional[dict]:
    """复用模板 10 的 verify：decode_token(token, 'access')。"""
    return decode_token(token, "access")


def _ok(body) -> dict:
    return {"status": 200, "body": body}


def _err(status: int, body: dict) -> dict:
    return {"status": status, "body": body}


class Gateway:
    """请求网关：``handle(request)`` 串起 白名单 → 认证 → 限流 → 路由。"""

    def __init__(
        self,
        *,
        verify: Optional[Callable[[str], Optional[dict]]] = None,
        whitelist: Optional[tuple] = None,
        rate_limiter: Optional[RateLimiter] = None,
        routes: Optional[dict] = None,
    ):
        self.verify = verify or _default_verify
        self.whitelist = set(whitelist if whitelist is not None else WHITELIST_PATHS)
        self.rate_limiter = rate_limiter or RateLimiter()
        self.routes = routes or {}

    def handle(self, request: Request) -> dict:
        # 1. 白名单跳过认证
        if request.path not in self.whitelist:
            auth = (request.headers.get("Authorization") or "").strip()
            token = auth[len("Bearer "):].strip() if auth.startswith("Bearer ") else ""
            if not token:
                return _err(401, {"detail": "未提供认证令牌", "error_code": AUTH_REQUIRED})
            user = self.verify(token)  # 复用模板 10
            if user is None:
                return _err(401, {"detail": "认证令牌无效或已过期", "error_code": AUTH_REQUIRED})
            request.user = user

        # 2. 限流（令牌桶，按端点类别 + 用户）
        identity = str(request.user.get("sub")) if request.user else "anon"
        if not self.rate_limiter.acquire(classify(request.path), identity):
            return _err(429, {"error": "rate_limit_exceeded", "message": "请求过于频繁，请稍后重试"})

        # 3. 路由
        handler = self.routes.get(request.path)
        if handler is None:
            return _err(404, {"detail": "路径不存在", "error_code": "NOT_FOUND"})
        return handler(request)
