"""Persona 角色系统：每个角色一份 yaml 配置，运行时过滤工具 + 注入变量 + 回退默认。

persona 管「工具白名单」（与系统角色 Role/鉴权/数据权限分离）：
- ``tools_for_persona`` 按工具注册时声明的 persona 过滤，未声明的工具一律隐藏（deny by default）；
- ``dispatch_tool`` 是护栏：越界工具调用（persona 白名单外）直接拦截；
- 数据权限由工具处理器内部依据鉴权 Role 判断（见 app.tools.query_order 的 can_access_row）。
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from ..llm.prompting import render_template
from ..tools import registry

CONFIG_DIR = Path(__file__).resolve().parent / "configs"

DEFAULT_PERSONA = "customer"
VALID_PERSONAS = ("customer", "agent", "admin")

_cache: dict = {}


def resolve_persona(name: str) -> str:
    """非法 persona 名 → 回退默认角色，不崩溃。"""
    return name if name in VALID_PERSONAS else DEFAULT_PERSONA


def load_config(name: str) -> dict:
    """加载 persona 配置（yaml），带缓存；非法名回退默认。"""
    name = resolve_persona(name)
    if name not in _cache:
        with open(CONFIG_DIR / f"{name}.yaml", encoding="utf-8") as f:
            _cache[name] = yaml.safe_load(f)
    return _cache[name]


def render_system_prompt(name: str, user_profile=None, context=None) -> str:
    """渲染 system_prompt 模板，注入 {user_profile} 与 {context}。"""
    cfg = load_config(name)
    return render_template(cfg["system_prompt"], {
        "user_profile": _fmt(user_profile),
        "context": _fmt(context),
    })


def tools_for_persona(name: str) -> list:
    """按 persona 过滤工具：只返回该 persona 白名单内的工具（deny by default）。"""
    name = resolve_persona(name)
    return [t for t in registry.all_tools() if t.allows(name)]


def tool_names_for_persona(name: str) -> list:
    return [t.name for t in tools_for_persona(name)]


def guard_tool_call(persona: str, tool_name: str) -> bool:
    """护栏：越界工具调用 → False。"""
    return registry.allows(tool_name, resolve_persona(persona))


def dispatch_tool(persona: str, tool_name: str, session, user: dict, args: dict) -> dict:
    """persona 感知分发：越界工具调用护栏拦截，异常不裸抛。"""
    persona = resolve_persona(persona)
    if not registry.allows(tool_name, persona):
        return {"error": f"工具 {tool_name} 不在 persona {persona} 白名单内，已拦截"}
    tool = registry.get(tool_name)
    if tool is None:
        return {"error": f"未知工具：{tool_name}"}
    try:
        return tool.function(session, **args, user=user)
    except Exception as e:  # noqa: BLE001
        return {"error": f"工具执行异常：{e}"}


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)
