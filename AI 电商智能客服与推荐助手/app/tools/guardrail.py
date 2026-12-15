"""四层护栏：前置条件 → 限流(call_limit) → 去重 → 审批，四层全过才执行工具。

- Layer 1 前置条件：字典，只有列出的工具才检查（如退款：订单存在且状态允许；查单：订单归属当前用户）；
- Layer 2 限流：按工具注册元数据 ``call_limit`` 限制单会话调用次数；
- Layer 3 去重：相同工具 + 相同参数（排序后）不重复调用；
- Layer 4 审批：未审批的破坏性工具返回 ``requires_approval_blocked``；
- 执行后剥离返回里的 ``_component`` / ``_route`` 特殊字段。
"""
from __future__ import annotations

from typing import Callable, Optional

from sqlalchemy import select

from ..config_loader import load_policies
from ..models import Order
from . import registry

# 可退款状态（对齐功能文档订单状态机）
REFUNDABLE_STATUSES = ("paid", "shipped", "delivered")


def _pre_query_order(session, user, args) -> Optional[str]:
    """查询订单前置条件：订单归属当前用户。"""
    order_no = args.get("order_id") or args.get("order_no")
    if not order_no:
        return "缺少订单号"
    order = session.execute(select(Order).where(Order.order_no == order_no)).scalar_one_or_none()
    if order is None:
        return "订单不存在"
    if order.user_id != user.get("sub"):
        return "订单不属于当前用户"
    return None


def _pre_refund(session, user, args) -> Optional[str]:
    """发起退款前置条件：订单存在且状态允许。"""
    order_id = args.get("order_id")
    order = session.get(Order, order_id) if order_id is not None else None
    if order is None:
        return "订单不存在"
    if order.status.value not in REFUNDABLE_STATUSES:
        return f"订单状态 {order.status.value} 不允许退款"
    return None


# 前置条件函数名 → 函数（逻辑在代码里，工具名 → 条件名 的映射在 configs/policies.json）
_PRECONDITION_FUNCTIONS: dict = {
    "query_order_ownership": _pre_query_order,
    "refundable": _pre_refund,
}


# 只有列出的工具才做前置检查（映射从 configs/policies.json 读）
DEFAULT_PRECONDITIONS: dict = {
    tool: _PRECONDITION_FUNCTIONS[cond_name]
    for tool, cond_name in load_policies()["preconditions"].items()
}

_STRIP_KEYS = ("_component", "_route")


def _freeze(obj):
    """递归规范化参数（排序后）用于去重键。"""
    if isinstance(obj, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in obj.items()))
    if isinstance(obj, list):
        return tuple(_freeze(v) for v in obj)
    return obj


def _strip(obj):
    """递归剥离返回里的 _component / _route 特殊字段。"""
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in _STRIP_KEYS}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


class Guardrail:
    """四层护栏（有状态：按会话维护调用计数 + 去重集合 + 审批集）。"""

    def __init__(self, preconditions: Optional[dict] = None, approved: Optional[set] = None):
        self.preconditions = preconditions if preconditions is not None else dict(DEFAULT_PRECONDITIONS)
        self.approved = set(approved or [])
        self._call_counts: dict = {}
        self._seen: set = set()

    def execute(self, tool_name: str, session, user: dict, args: dict) -> dict:
        tool = registry.get(tool_name)
        if tool is None:
            return {"error": f"未知工具：{tool_name}"}
        args = dict(args or {})

        # Layer 1：前置条件（只有列出的工具才检查）
        check = self.preconditions.get(tool_name)
        if check is not None:
            err = check(session, user, args)
            if err:
                return {"error": f"前置条件不满足：{err}"}

        # Layer 2：限流 call_limit（来自工具注册元数据）
        count = self._call_counts.get(tool_name, 0)
        if count >= tool.call_limit:
            return {"error": f"工具 {tool_name} 超过 call_limit={tool.call_limit}"}
        self._call_counts[tool_name] = count + 1

        # Layer 3：去重（相同工具 + 相同参数（排序后）不重复调用）
        key = (tool_name, _freeze(args))
        if key in self._seen:
            return {"error": f"工具 {tool_name} 相同参数重复调用，已去重"}
        self._seen.add(key)

        # Layer 4：审批（未审批的破坏性工具 blocked）
        if tool.destructive and tool_name not in self.approved:
            return {"error": "requires_approval_blocked"}

        try:
            result = tool.function(session, **args, user=user)
        except Exception as e:  # noqa: BLE001 —— 不向模型抛原始异常
            return {"error": f"工具执行异常：{e}"}

        # 执行后剥离特殊字段
        return _strip(result)
