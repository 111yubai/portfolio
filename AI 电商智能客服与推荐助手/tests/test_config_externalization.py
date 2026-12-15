"""配置外置化测试：tools.json / policies.json / prompts.json 加载与一致性。"""
from __future__ import annotations

from app.approval import APPROVAL_REQUIRED
from app.config_loader import load_policies, load_prompts, load_tools
from app.tools import get
from app.tools.guardrail import DEFAULT_PRECONDITIONS


def test_tools_json_has_all_catalog_tools():
    assert set(load_tools()) == {
        "recommend_product", "chat", "query_order",
        "handle_ticket", "approve_refund", "manage_product", "manage_knowledge",
    }


def test_tools_json_registry_consistency():
    """tools.json 与注册表元数据一致（persona/call_limit/破坏性/参数/返回）。"""
    for name, cfg in load_tools().items():
        tool = get(name)
        assert tool is not None, f"工具 {name} 未注册"
        assert tool.personas == cfg["personas"]
        assert tool.call_limit == cfg["call_limit"]
        assert tool.destructive == cfg["destructive"]
        assert tool.params == cfg["params"]
        assert tool.returns == cfg["returns"]


def test_policies_approval_required_loaded():
    assert APPROVAL_REQUIRED == {
        "refund": "refund",
        "return": "return_exchange",
        "cancel_order": "cancel_order",
    }


def test_policies_preconditions_loaded():
    # query_order 有前置条件（订单归属校验），且是真实函数
    assert "query_order" in DEFAULT_PRECONDITIONS
    assert callable(DEFAULT_PRECONDITIONS["query_order"])


def test_prompts_chat_system_loaded():
    from app.services.agent import CHAT_SYSTEM_PROMPT
    assert "电商售后客服" in CHAT_SYSTEM_PROMPT
    assert load_prompts()["chat_system_prompt"] == CHAT_SYSTEM_PROMPT
