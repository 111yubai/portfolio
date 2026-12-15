"""评价情感分类提示词：从 prompts/ 加载模板并注入输出 JSON Schema 与枚举。"""
from __future__ import annotations

import json

from ..llm.prompting import load_prompt, render_template
from .schema import SENTIMENT_LABELS, output_json_schema


def build_system_prompt() -> str:
    """系统提示词：人设 + 约束 + 输出规则（含 JSON Schema）+ few-shot。"""
    template = load_prompt("sentiment_system.txt")
    return render_template(template, {
        "output_schema": json.dumps(output_json_schema(), ensure_ascii=False, indent=2),
        "sentiment_labels": "、".join(SENTIMENT_LABELS),
    })


def build_user_prompt(*, text: str) -> str:
    """用户提示词：运行时替换 {text}。"""
    template = load_prompt("sentiment_user.txt")
    return render_template(template, {"text": text})
