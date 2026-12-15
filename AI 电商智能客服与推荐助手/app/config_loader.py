"""configs/ 目录统一加载：tools.json / policies.json / prompts.json（配置外置化）。

- 元数据（工具 persona 白名单 / call_limit / 破坏性 / 审批清单 / 前置条件映射 / 提示词）从 JSON 读，
  逻辑仍留在代码里，改配置不改代码；
- 加载带缓存，缺失文件/字段抛 KeyError（fail-fast，不静默）。
"""
from __future__ import annotations

import json
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parent.parent / "configs"

_cache: dict = {}


def _load(name: str) -> dict:
    if name not in _cache:
        with open(CONFIG_DIR / name, encoding="utf-8") as f:
            _cache[name] = json.load(f)
    return _cache[name]


def load_tools() -> dict:
    """返回 {tool_name: metadata}。"""
    data = _load("tools.json")
    return {t["name"]: t for t in data["tools"]}


def load_policies() -> dict:
    return _load("policies.json")


def load_prompts() -> dict:
    return _load("prompts.json")
