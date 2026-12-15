"""Agent 工具：函数 + docstring + 元数据（persona 白名单 / call_limit / 破坏性）一次注册。"""
from . import catalog  # noqa: F401 —— 注册全部工具（含桩）
from .guardrail import DEFAULT_PRECONDITIONS, Guardrail
from .query_order import query_order  # noqa: F401 —— 导入即完成注册
from .registry import Tool, allows, all_tools, dispatch, get, register

__all__ = [
    "DEFAULT_PRECONDITIONS",
    "Guardrail",
    "Tool",
    "allows",
    "all_tools",
    "dispatch",
    "get",
    "query_order",
    "register",
]
