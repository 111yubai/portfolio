"""商品推荐提示词：从 prompts/ 加载模板并注入输出 JSON Schema 与枚举。"""
from __future__ import annotations

import json

from ..llm.prompting import load_prompt, render_template
from .schema import EXCLUDE_REASONS, output_json_schema


def build_system_prompt() -> str:
    """系统提示词：人设 + 约束 + 输出规则（含 JSON Schema）+ 领域规则 + few-shot。"""
    template = load_prompt("recommend_system.txt")
    return render_template(template, {
        "output_schema": json.dumps(output_json_schema(), ensure_ascii=False, indent=2),
        "exclude_reasons": "、".join(EXCLUDE_REASONS),
    })


def build_user_prompt(*, user_profile: dict, products: list, query: str) -> str:
    """用户提示词：运行时替换 {user_profile} / {product_json} / {query}。"""
    template = load_prompt("recommend_user.txt")
    return render_template(template, {
        "user_profile": json.dumps(user_profile, ensure_ascii=False, indent=2),
        "product_json": json.dumps(products, ensure_ascii=False, indent=2),
        "query": query,
    })
