"""search_product MCP 工具测试：schema / 正常 / 边界 / 异常 / 审批门。"""
from __future__ import annotations

import asyncio
import json

from app.mcp import (
    CATEGORY_ENUM,
    SEARCH_PRODUCT_SCHEMA,
    approval_required,
    dispatch,
    register,
    search_product,
)


def _items(*names):
    return [{"id": i, "name": n} for i, n in enumerate(names, start=1)]


# ---------- schema ----------

def test_schema_complete():
    s = SEARCH_PRODUCT_SCHEMA
    assert s["name"] == "search_product"
    assert "何时该用" in s["description"] and "何时不该用" in s["description"]
    assert s["inputSchema"]["required"] == ["keyword"]
    props = s["inputSchema"]["properties"]
    assert props["keyword"]["type"] == "string"
    assert props["category"]["type"] == "string"
    assert props["category"]["enum"] == CATEGORY_ENUM
    assert props["category"]["default"] == ""
    assert s["destructive_level"] == "read_only"


# ---------- 正常 ----------

def test_normal_returns_structured_json():
    r = search_product("蓝牙", search_fn=lambda k, c: _items("蓝牙耳机", "蓝牙音箱"))
    assert r == {"products": _items("蓝牙耳机", "蓝牙音箱")}


def test_category_passed_to_search():
    seen = {}

    def fn(k, c):
        seen["k"], seen["c"] = k, c
        return _items("x")

    search_product("耳机", category="数码", search_fn=fn)
    assert seen == {"k": "耳机", "c": "数码"}


# ---------- 边界：缺参数 / 非法枚举 / 待定 ----------

def test_missing_keyword():
    for kw in (None, "", "   "):
        r = search_product(kw)
        assert "error" in r and "keyword" in r["error"]


def test_invalid_enum():
    r = search_product("蓝牙", category="electronics")
    assert "error" in r and "category" in r["error"]


def test_tbd_keyword_intercepted():
    for kw in ("待定", "TBD", "TODO"):
        r = search_product(kw)
        assert "error" in r


def test_tbd_category_filled_default():
    seen = {}

    def fn(k, c):
        seen["c"] = c
        return _items("x")

    r = search_product("蓝牙", category="待定", search_fn=fn)
    assert seen["c"] == ""  # 待定 → 补全默认
    assert r == {"products": _items("x")}


# ---------- 异常：依赖不可用 / 非列表兜底 ----------

def test_dependency_unavailable():
    def boom(k, c):
        raise RuntimeError("backend down")

    r = search_product("蓝牙", search_fn=boom)
    assert "error" in r and "不可用" in r["error"]


def test_non_list_normalized():
    r = search_product("蓝牙", search_fn=lambda k, c: "not-a-list")
    assert r == {"products": []}


# ---------- 审批门 ----------

def test_read_only_not_in_approval():
    assert approval_required("search_product") is False


def test_destructive_blocked_until_approved():
    def delete_product(**kwargs):
        return {"ok": True}

    register(
        {"name": "delete_product", "destructive_level": "needs_approval", "inputSchema": {}},
        delete_product,
        destructive_level="needs_approval",
    )
    assert approval_required("delete_product") is True

    # 未审批 → blocked
    blocked = dispatch("delete_product", {}, approved=None)
    assert "error" in blocked and "审批" in blocked["error"]

    # 审批通过 → 放行
    allowed = dispatch("delete_product", {}, approved={"delete_product"})
    assert allowed == {"ok": True}


def test_dispatch_unknown_tool():
    r = dispatch("not_a_tool", {})
    assert "error" in r and "未知工具" in r["error"]


# ---------- MCP SDK 注册 ----------

def _list_tools():
    from app.mcp.server import mcp

    async def go():
        return await mcp.list_tools()
    return asyncio.run(go())


def _call_tool(name, args):
    from app.mcp.server import mcp

    async def go():
        return await mcp.call_tool(name, args)
    return asyncio.run(go())


def _call_result_data(result) -> dict:
    sc = getattr(result, "structuredContent", None)
    if sc is not None:
        return sc
    return json.loads(result.content[0].text)


def test_server_registers_tool_with_enum():
    tools = _list_tools()
    names = [t.name for t in tools]
    assert "search_product" in names
    t = next(t for t in tools if t.name == "search_product")
    assert t.input_schema["required"] == ["keyword"]
    props = t.input_schema["properties"]
    assert props["category"]["enum"] == CATEGORY_ENUM  # SDK schema 也带枚举
    assert props["category"]["default"] == ""
    assert "何时该用" in t.description and "何时不该用" in t.description


def test_server_call_tool_error_path():
    # keyword 为空 → handler 拦截（不联网），经 MCP 返回 error
    result = _call_tool("search_product", {"keyword": ""})
    assert _call_result_data(result)["error"]

