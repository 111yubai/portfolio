"""提示词模板加载与占位符渲染。

提示词模板存项目根 ``prompts/`` 目录，占位符用 ``{变量名}`` 标注；
渲染时只替换已知占位符，未知占位符直接报错（防笔误）。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Match

PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"

_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def load_prompt(name: str) -> str:
    """从 prompts/ 目录按文件名读取模板原文。"""
    return (PROMPTS_DIR / name).read_text(encoding="utf-8")


def render_template(template: str, variables: dict) -> str:
    """替换模板中的 ``{变量名}`` 占位符；未知占位符抛 KeyError。"""
    def repl(m: Match) -> str:
        key = m.group(1)
        if key not in variables:
            raise KeyError(f"提示词模板引用了未提供的变量：{{{key}}}")
        return str(variables[key])
    return _PLACEHOLDER.sub(repl, template)
