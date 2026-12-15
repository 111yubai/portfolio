"""工具元数据外置化：从 configs/tools.json 读取并注册（逻辑仍在代码里）。"""
from __future__ import annotations

from ..config_loader import load_tools
from .registry import register


def tool_metadata(name: str) -> dict:
    cfg = load_tools().get(name)
    if cfg is None:
        raise KeyError(f"configs/tools.json 缺少工具 {name}")
    return cfg


def register_from_config(fn):
    """按函数名从 tools.json 读取元数据（persona/call_limit/破坏性等）并注册。"""
    cfg = tool_metadata(fn.__name__)
    register(fn.__name__, personas=cfg["personas"], call_limit=cfg["call_limit"],
             destructive=cfg["destructive"], description=cfg.get("description", ""),
             params=cfg.get("params"), returns=cfg.get("returns"))(fn)
    return fn
