"""认证授权：HS256 JWT（access 1h / refresh 7d）+ 权限矩阵依赖 + 行级范围 + 限流。

- get_current_user：缺/无效 token → 401
- require_permission(resource, operation)：RBAC 矩阵，未列出 → 403
- enforce_row_scope：数据范围收窄，越界 → 403
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
from typing import Callable, Optional

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..config import ACCESS_TOKEN_TTL, JWT_SECRET, REFRESH_TOKEN_TTL
from ..db import get_db
from ..rbac import can_access_row, check_permission
from ..services.breakglass import get_active_breakglass, record_breakglass_use
from .errors import ApiError, ErrorCode

_bearer = HTTPBearer(auto_error=False)


# ---------- JWT（HS256） ----------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sign(data: str) -> str:
    return _b64url(hmac.new(JWT_SECRET.encode(), data.encode(), hashlib.sha256).digest())


def create_token(user_id: int, role: str, token_type: str, ttl: int) -> str:
    now = int(time.time())
    payload = {"sub": user_id, "role": role, "type": token_type, "iat": now, "exp": now + ttl}
    header = {"alg": "HS256", "typ": "JWT"}
    h = _b64url(json.dumps(header, separators=(",", ":")).encode())
    p = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    return f"{h}.{p}.{_sign(f'{h}.{p}')}"


def create_access_token(user_id: int, role: str) -> str:
    return create_token(user_id, role, "access", ACCESS_TOKEN_TTL)


def create_refresh_token(user_id: int, role: str) -> str:
    return create_token(user_id, role, "refresh", REFRESH_TOKEN_TTL)


def decode_token(token: str, expected_type: Optional[str] = None) -> Optional[dict]:
    """校验签名与过期，返回 payload；失败返回 None。"""
    try:
        h, p, sig = token.split(".")
        if not hmac.compare_digest(sig, _sign(f"{h}.{p}")):
            return None
        payload = json.loads(_b64url_decode(p))
        if payload.get("exp", 0) < time.time():
            return None
        if expected_type is not None and payload.get("type") != expected_type:
            return None
        return payload
    except Exception:
        return None


# ---------- 口令（演示用 sha256，生产替换为 bcrypt/argon2） ----------
def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(password: str, hashed: str) -> bool:
    return hmac.compare_digest(hash_password(password), hashed)


# ---------- 依赖 ----------
def get_current_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> dict:
    if credentials is None:
        raise ApiError(401, ErrorCode.UNAUTHORIZED.value, "未认证：缺少 token")
    payload = decode_token(credentials.credentials, expected_type="access")
    if payload is None:
        raise ApiError(401, ErrorCode.UNAUTHORIZED.value, "未认证：token 无效或已过期")
    return payload


def require_permission(resource: str, operation: str) -> Callable:
    """RBAC 矩阵 + 临时提权（break-glass）回退：未列出且无有效提权 → 403。"""

    def dep(current_user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
        if check_permission(current_user["role"], resource, operation):
            return current_user
        # 未命中 RBAC → 尝试临时提权（有效期内视为 admin 同权，并审计）
        grant = get_active_breakglass(db, current_user["sub"])
        if grant is not None and check_permission("admin", resource, operation):
            record_breakglass_use(db, current_user, resource, operation)
            return current_user
        raise ApiError(
            403, ErrorCode.FORBIDDEN.value,
            f"越权：{current_user['role']} 无 {resource}:{operation} 权限",
        )

    return dep


def enforce_row_scope(
    current_user: dict,
    resource: str,
    *,
    owner_id: Optional[int] = None,
    assigned_agent_id: Optional[int] = None,
) -> None:
    """行级收窄：越界抛 403（不靠角色名判断，走 RBAC row_scope）。"""
    if not can_access_row(
        current_user["role"], resource, current_user["sub"],
        owner_id=owner_id, assigned_agent_id=assigned_agent_id,
    ):
        raise ApiError(403, ErrorCode.FORBIDDEN.value, "越权：无权访问该数据")


class RateLimiter:
    """固定窗口限流（进程内）。"""

    def __init__(self, limit: int, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._hits: dict = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if now - t < self.window]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True


def rate_limited(limiter: RateLimiter) -> Callable:
    def dep(request: Request):
        key = request.client.host if request.client else "unknown"
        if not limiter.check(key):
            raise ApiError(429, ErrorCode.RATE_LIMITED.value, "请求过于频繁，请稍后再试")

    return dep
