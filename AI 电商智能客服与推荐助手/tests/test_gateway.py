"""请求网关测试：认证 / 401 / 429 / 白名单 / 令牌桶。"""
from __future__ import annotations

from app.api.security import create_access_token, create_token, decode_token
from app.gateway import (
    AUTH_REQUIRED,
    Gateway,
    RateLimiter,
    Request,
    TokenBucket,
    classify,
)


def _handler(request=None):
    return {"status": 200, "body": {"code": "OK"}}


def _gw(routes=None, rate_limiter=None):
    return Gateway(routes=routes or {"/products": _handler}, rate_limiter=rate_limiter)


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- 认证成功 ----------

def test_auth_success():
    token = create_access_token(1, "customer")
    gw = _gw()
    r = gw.handle(Request("/products", _auth(token)))
    assert r["status"] == 200
    assert r["body"] == {"code": "OK"}


def test_auth_success_sets_user():
    token = create_access_token(7, "agent")
    seen = {}

    def handler(req):
        seen["user"] = req.user
        return {"status": 200, "body": {}}

    gw = Gateway(routes={"/orders": handler})
    r = gw.handle(Request("/orders", _auth(token)))
    assert r["status"] == 200
    assert seen["user"]["sub"] == 7 and seen["user"]["role"] == "agent"


# ---------- 无 token / 过期 / 无效 → 401 ----------

def test_no_token_401():
    r = _gw().handle(Request("/products", {}))
    assert r["status"] == 401
    assert r["body"] == {"detail": "未提供认证令牌", "error_code": AUTH_REQUIRED}


def test_expired_token_401():
    expired = create_token(1, "customer", "access", -10)  # exp 在过去
    r = _gw().handle(Request("/products", _auth(expired)))
    assert r["status"] == 401
    assert r["body"]["error_code"] == AUTH_REQUIRED


def test_invalid_token_401():
    r = _gw().handle(Request("/products", _auth("not-a-real-token")))
    assert r["status"] == 401


# ---------- 白名单跳过认证 ----------

def test_whitelist_skips_auth():
    gw = Gateway(routes={"/auth/login": _handler, "/auth/register": _handler, "/health": _handler})
    for path in ("/auth/login", "/auth/register", "/health"):
        r = gw.handle(Request(path, {}))  # 无 token
        assert r["status"] == 200, f"{path} 应跳过认证放行"


# ---------- 限流 → 429（令牌桶） ----------

def test_rate_limit_429():
    limiter = RateLimiter({"ai": {"rate": 10.0, "burst": 1}, "read": {"rate": 100.0, "burst": 100}})
    token = create_access_token(1, "customer")
    gw = Gateway(routes={"/chat": _handler}, rate_limiter=limiter)

    r1 = gw.handle(Request("/chat", _auth(token)))
    assert r1["status"] == 200
    r2 = gw.handle(Request("/chat", _auth(token)))
    assert r2["status"] == 429
    assert r2["body"] == {"error": "rate_limit_exceeded", "message": "请求过于频繁，请稍后重试"}


def test_per_user_buckets():
    limiter = RateLimiter({"ai": {"rate": 10.0, "burst": 1}, "read": {"rate": 100.0, "burst": 100}})
    gw = Gateway(routes={"/chat": _handler}, rate_limiter=limiter)
    t1 = create_access_token(1, "customer")
    t2 = create_access_token(2, "customer")

    assert gw.handle(Request("/chat", _auth(t1)))["status"] == 200
    assert gw.handle(Request("/chat", _auth(t2)))["status"] == 200  # 不同用户不同桶
    assert gw.handle(Request("/chat", _auth(t1)))["status"] == 429  # 用户 1 桶已耗尽


# ---------- 令牌桶 / 分类 ----------

def test_token_bucket_burst():
    b = TokenBucket(rate=10.0, burst=2)
    assert b.acquire() is True
    assert b.acquire() is True
    assert b.acquire() is False  # 桶空


def test_classify():
    assert classify("/chat") == "ai"
    assert classify("/recommend") == "ai"
    assert classify("/products") == "read"
    assert classify("/auth/login") == "read"


# ---------- 认证复用模板 10（不重复实现） ----------

def test_reuse_template10_verify(monkeypatch):
    calls = []

    def fake_verify(token):
        calls.append(token)
        return decode_token(token, "access")  # 仍然走模板 10

    token = create_access_token(1, "customer")
    gw = Gateway(verify=fake_verify, routes={"/products": _handler})
    r = gw.handle(Request("/products", _auth(token)))
    assert r["status"] == 200
    assert calls == [token]  # 网关用注入的 verify 验证
