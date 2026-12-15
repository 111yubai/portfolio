"""Agent 工具注册表：函数 + 元数据（persona 白名单 / call_limit / 破坏性）一次注册。

安全默认：未列入 ``personas`` 白名单的角色一律 deny；分发时统一做
persona 校验 → 参数校验 → 调用 → 返回校验，始终返回 JSON dict、不裸抛异常。
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Callable, Optional

_REGISTRY: dict = {}


@dataclass
class Tool:
    name: str
    function: Callable
    description: str
    personas: list          # persona 白名单（deny by default）
    call_limit: int         # 单次对话最多调用次数
    destructive: bool       # 破坏性（需审批门）
    params: dict = field(default_factory=dict)    # 参数 JSON schema（含 required）
    returns: Optional[dict] = None                # 成功返回结构模板（用于缺字段补全）
    docstring: str = ""

    def allows(self, persona: str) -> bool:
        return persona in self.personas


def register(name, *, personas, call_limit, destructive, description="", params=None, returns=None):
    """工具注册装饰器：元数据一次写全。"""
    def deco(fn):
        _REGISTRY[name] = Tool(
            name=name,
            function=fn,
            description=description,
            personas=list(personas),
            call_limit=call_limit,
            destructive=destructive,
            params=params or {},
            returns=returns,
            docstring=(fn.__doc__ or "").strip(),
        )
        return fn
    return deco


def get(name: str) -> Optional[Tool]:
    return _REGISTRY.get(name)


def allows(name: str, persona: str) -> bool:
    tool = _REGISTRY.get(name)
    return tool is not None and tool.allows(persona)


def all_tools() -> list:
    """返回全部已注册工具（含未实现的桩），供 persona 过滤。"""
    return list(_REGISTRY.values())


def dispatch(name: str, session, user: dict, args: dict) -> dict:
    """统一分发：persona 白名单 → 参数校验 → 调用 → 返回校验。始终返回 JSON dict。"""
    tool = _REGISTRY.get(name)
    if tool is None:
        return {"error": f"未知工具：{name}"}

    role = user.get("role") if isinstance(user, dict) else None
    if not tool.allows(role):
        return {"error": f"工具 {name} 未授权给角色 {role}（deny by default）"}

    for pname in (tool.params.get("required") or []):
        val = args.get(pname)
        if val is None or val == "":
            return {"error": f"缺少必填参数：{pname}"}

    try:
        result = tool.function(session, **args, user=user)
    except Exception as e:  # noqa: BLE001 —— 工具异常统一转错误，不向上裸抛
        return {"error": f"工具执行异常：{e}"}

    return _validate_return(result, tool.returns)


def _validate_return(result, returns: Optional[dict]) -> dict:
    """返回校验：非 JSON/非对象 → 拦截；成功返回按模板补全缺字段。"""
    try:
        json.dumps(result)
    except (TypeError, ValueError):
        return {"error": f"工具返回非 JSON：{type(result).__name__}"}
    if not isinstance(result, dict):
        return {"error": f"工具返回非对象：{type(result).__name__}"}
    if "error" in result:
        return result
    if returns is not None:
        return _fill(result, returns)
    return result


def _fill(data: dict, template: dict) -> dict:
    """递归补全缺失字段（缺字段 → 用模板默认值）。"""
    out = dict(data)
    for k, v in template.items():
        if k not in out:
            out[k] = copy.deepcopy(v)
        elif isinstance(v, dict) and isinstance(out[k], dict):
            out[k] = _fill(out[k], v)
    return out
