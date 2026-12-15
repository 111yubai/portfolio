"""Agent Persona 角色系统：customer / agent / admin 各自工具白名单 + system_prompt。"""
from .manager import (
    DEFAULT_PERSONA,
    VALID_PERSONAS,
    dispatch_tool,
    guard_tool_call,
    load_config,
    render_system_prompt,
    resolve_persona,
    tool_names_for_persona,
    tools_for_persona,
)

__all__ = [
    "DEFAULT_PERSONA",
    "VALID_PERSONAS",
    "dispatch_tool",
    "guard_tool_call",
    "load_config",
    "render_system_prompt",
    "resolve_persona",
    "tool_names_for_persona",
    "tools_for_persona",
]
