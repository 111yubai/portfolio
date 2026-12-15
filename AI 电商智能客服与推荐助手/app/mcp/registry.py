"""MCP 工具注册表：schema + 处理函数 + 破坏性等级 + 人工审批门。

- 破坏性等级非 ``read_only`` 的工具自动进入「需人工审批」清单（``_APPROVAL_REQUIRED``）；
- ``dispatch`` 统一做审批门 + 错误兜底，绝不向模型抛原始异常。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

_REGISTRY: dict = {}
_APPROVAL_REQUIRED: set = set()  # 需人工审批的工具名清单


@dataclass
class MCPTool:
    name: str
    schema: dict
    handler: Callable
    destructive_level: str  # read_only / needs_approval


def register(schema: dict, handler: Callable, destructive_level: str = "read_only") -> Callable:
    """按 schema 注册工具；破坏性等级非 read_only → 加入需人工审批清单。"""
    name = schema["name"]
    _REGISTRY[name] = MCPTool(
        name=name, schema=schema, handler=handler, destructive_level=destructive_level,
    )
    if destructive_level != "read_only":
        _APPROVAL_REQUIRED.add(name)
    return handler


def get(name: str) -> Optional[MCPTool]:
    return _REGISTRY.get(name)


def approval_required(name: str) -> bool:
    """该工具是否需人工审批。"""
    return name in _APPROVAL_REQUIRED


def approval_list() -> set:
    return set(_APPROVAL_REQUIRED)


def dispatch(name: str, args: dict, approved: Optional[set] = None) -> dict:
    """统一分发：审批门 → 调用 → 异常兜底。始终返回 dict，不裸抛。"""
    tool = _REGISTRY.get(name)
    if tool is None:
        return {"error": f"未知工具：{name}"}
    if tool.destructive_level != "read_only" and name not in (approved or set()):
        return {"error": f"工具 {name} 为破坏性工具，未经人工审批，已阻断"}
    try:
        return tool.handler(**args)
    except Exception as e:  # noqa: BLE001 —— 不向模型抛原始异常
        return {"error": f"工具执行异常：{e}"}
