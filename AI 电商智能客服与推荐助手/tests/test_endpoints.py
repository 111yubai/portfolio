"""API 端点清单测试：完整性 / 字段 / 权限 / 错误码 / 无待定。"""
from __future__ import annotations

from pathlib import Path

from app.api.endpoints import VALID_ERRORS, VALID_ROLES, contains_tbd, load_endpoints, validate_endpoints


def _find(eps, method, path):
    for e in eps:
        if e["method"] == method and e["path"] == path:
            return e
    raise AssertionError(f"端点不存在：{method} {path}")


# ---------- 完整性：每个端点方法/路径/请求/响应/错误码齐全 ----------

def test_endpoints_complete():
    assert validate_endpoints() == []


def test_no_tbd():
    raw = (Path(__file__).resolve().parent.parent / "app" / "api" / "endpoints.json").read_text(encoding="utf-8")
    assert contains_tbd(raw) is False


def test_known_endpoints_present():
    eps = load_endpoints()["endpoints"]
    keys = {(e["method"], e["path"]) for e in eps}
    for k in [("POST", "/auth/login"), ("GET", "/products"), ("POST", "/recommend"),
              ("GET", "/orders/{id}"), ("POST", "/tickets/refund"),
              ("POST", "/tickets/{id}/approve"), ("POST", "/chat")]:
        assert k in keys, f"缺端点 {k}"


def test_no_duplicate_endpoints():
    eps = load_endpoints()["endpoints"]
    keys = [(e["method"], e["path"]) for e in eps]
    assert len(keys) == len(set(keys))


# ---------- 字段：抽查请求体字段名/类型/必填齐全 ----------

def test_spot_check_fields():
    eps = load_endpoints()["endpoints"]
    login = _find(eps, "POST", "/auth/login")
    fields = {f["name"]: f for f in login["request"]["body"]}
    assert fields["username"]["type"] == "string" and fields["username"]["required"] is True
    assert fields["password"]["type"] == "string" and fields["password"]["required"] is True

    review = _find(eps, "POST", "/reviews")
    rating = {f["name"]: f for f in review["request"]["body"]}["rating"]
    assert rating["type"] == "int" and rating["enum"] == [1, 2, 3, 4, 5]


# ---------- 权限：抽查端点角色明确，deny by default ----------

def test_spot_check_permission():
    eps = load_endpoints()["endpoints"]
    assert _find(eps, "POST", "/products")["roles"] == ["admin"]           # 未列出的角色禁止
    assert _find(eps, "POST", "/tickets/refund")["roles"] == ["customer"]  # 发起退款
    assert _find(eps, "POST", "/tickets/{id}/approve")["roles"] == ["agent", "admin"]
    # 所有角色值合法
    for e in eps:
        for r in e["roles"]:
            assert r in VALID_ROLES


# ---------- 错误码：抽查与模板 8 一致 ----------

def test_spot_check_errors():
    eps = load_endpoints()["endpoints"]
    for e in eps:
        for code in e["errors"]:
            assert code in VALID_ERRORS
    # 受保护端点带 401；越权端点带 403
    assert 401 in _find(eps, "GET", "/products")["errors"]
    assert 403 in _find(eps, "POST", "/products")["errors"]


# ---------- 列表分页 / 异步标注 ----------

def test_pagination_present_on_lists():
    eps = load_endpoints()["endpoints"]
    for path in ("/products", "/orders", "/tickets"):
        e = _find(eps, "GET", path)
        assert any(q["name"] == "page" for q in e["request"].get("query", []))


def test_async_endpoint_returns_task_id():
    eps = load_endpoints()["endpoints"]
    analyze = _find(eps, "POST", "/reviews/analyze")
    assert analyze.get("async") is True
    assert any(f["name"] == "task_id" for f in analyze["response"]["body"])
