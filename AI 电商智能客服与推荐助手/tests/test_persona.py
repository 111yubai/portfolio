"""Agent Persona 角色系统测试：工具过滤 / deny by default / 回退 / 变量注入 / 分离。"""
from __future__ import annotations

from app.persona import (
    DEFAULT_PERSONA,
    dispatch_tool,
    guard_tool_call,
    load_config,
    render_system_prompt,
    resolve_persona,
    tool_names_for_persona,
    tools_for_persona,
)


# ---------- 过滤：每个角色只见自己白名单工具 ----------

def test_filter_customer_tools():
    assert set(tool_names_for_persona("customer")) == {"recommend_product", "query_order", "chat"}


def test_filter_agent_tools():
    assert set(tool_names_for_persona("agent")) == {"query_order", "handle_ticket", "approve_refund"}


def test_filter_admin_tools():
    assert set(tool_names_for_persona("admin")) == {"manage_product", "manage_knowledge"}


def test_tool_sets_are_isolated():
    customer = set(tool_names_for_persona("customer"))
    agent = set(tool_names_for_persona("agent"))
    admin = set(tool_names_for_persona("admin"))
    # 相互隔离：除 query_order 外（customer+agent 共有）无交集
    assert customer.isdisjoint(admin)
    assert agent.isdisjoint(admin)
    assert (customer & agent) == {"query_order"}


# ---------- 默认：未声明 persona 的工具不出现 ----------

def test_undeclared_persona_hidden():
    from app.tools.registry import register

    def stub(session, **kw):
        return {}

    register("hidden_tool", personas=[], call_limit=1, destructive=False)(stub)
    for p in ("customer", "agent", "admin"):
        assert "hidden_tool" not in tool_names_for_persona(p)


# ---------- 回退：非法 persona → 默认角色 ----------

def test_fallback_invalid_persona():
    assert DEFAULT_PERSONA == "customer"
    assert resolve_persona("nonexistent") == "customer"
    assert resolve_persona("") == "customer"
    assert resolve_persona(None) == "customer"
    # 工具过滤也回退到默认角色
    assert set(tool_names_for_persona("bogus")) == set(tool_names_for_persona("customer"))


# ---------- 变量注入 ----------

def test_injection_user_profile_and_context():
    s = render_system_prompt(
        "customer",
        user_profile={"tags": ["数码爱好者"], "allergies": []},
        context="购物车有 1 件商品",
    )
    assert "数码爱好者" in s
    assert "购物车有 1 件商品" in s
    assert "{user_profile}" not in s
    assert "{context}" not in s


def test_injection_no_placeholder_left_for_all():
    for p in ("customer", "agent", "admin"):
        s = render_system_prompt(p, user_profile={"name": "张三"}, context="ctx")
        assert "{user_profile}" not in s
        assert "{context}" not in s


# ---------- 越界工具调用 → 护栏拦截 ----------

def test_guardrail_out_of_scope():
    assert guard_tool_call("customer", "recommend_product") is True
    assert guard_tool_call("customer", "manage_product") is False  # admin 工具越界
    assert guard_tool_call("agent", "approve_refund") is True
    assert guard_tool_call("agent", "manage_knowledge") is False


def test_dispatch_tool_blocked_out_of_scope():
    r = dispatch_tool("customer", "manage_product", None, {"role": "customer", "sub": 1}, {})
    assert "error" in r and "拦截" in r["error"]


# ---------- persona 与系统角色 Role 分离 ----------

def test_role_persona_separation():
    # user dict 的 Role 是 admin，但 persona 显式传 customer → 可见性由 persona 决定
    r = dispatch_tool("customer", "manage_product", None, {"role": "admin", "sub": 1}, {})
    assert "error" in r and "拦截" in r["error"]
    # 同 Role=admin，persona=admin 则可调
    assert guard_tool_call("admin", "manage_product") is True


# ---------- yaml 配置与注册表一致 ----------

def test_config_tools_match_registry():
    for p in ("customer", "agent", "admin"):
        cfg = load_config(p)
        assert cfg["name"] == p
        assert set(cfg["tools"]) == set(tool_names_for_persona(p))
