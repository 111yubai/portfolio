"""商品推荐结构化输出编排：组提示词 → 调 LLM → 解析 → 校验 → 重试 → 兜底。

复用通用引擎 ``app.llm.structured.run_structured``；本模块只负责：
- 提示词组装；
- 推荐专用 LLM 配置；
- 领域交叉校验（价格/库存一致性、库存为 0 强制剔除）。
"""
from __future__ import annotations

from typing import Callable, Optional

from ..llm.structured import StructuredResult, extract_json, run_structured
from .prompts import build_system_prompt, build_user_prompt
from .schema import RecommendOutput, cross_check

# LLM 调用签名：llm_call(prompt, **llm_kwargs) -> str；硬失败（全 provider 失败）可抛异常。
LLMCall = Callable[..., str]

DEFAULT_LLM_CONFIG: dict = {
    "temperature": 0.3,
    "response_format": {"type": "json_object"},
    "max_tokens": 1500,
}

# 向后兼容别名
RecommendResult = StructuredResult

__all__ = [
    "DEFAULT_LLM_CONFIG",
    "LLMCall",
    "RecommendResult",
    "extract_json",
    "recommend_with_client",
    "run_recommend",
]


def run_recommend(
    user_profile: dict,
    products: list,
    query: str,
    llm_call: LLMCall,
    *,
    max_retries: int = 2,
    llm_config: Optional[dict] = None,
) -> RecommendResult:
    """单次推荐结构化输出（含重试 + 兜底）。"""
    config = dict(DEFAULT_LLM_CONFIG)
    if llm_config:
        config.update(llm_config)

    system = build_system_prompt()
    base_user = build_user_prompt(user_profile=user_profile, products=products, query=query)

    def _extra(output: RecommendOutput) -> list:
        return cross_check(output, products)

    return run_structured(
        system_prompt=system,
        user_prompt=base_user,
        model=RecommendOutput,
        llm_call=llm_call,
        llm_config=config,
        max_retries=max_retries,
        extra_validate=_extra,
    )


def recommend_with_client(
    user_profile: dict,
    products: list,
    query: str,
    client,
    *,
    max_retries: int = 2,
    llm_config: Optional[dict] = None,
) -> RecommendResult:
    """对接 ``app.llm.LLMClient`` 的便捷入口（``generate_text`` 返回 LLMResult）。"""
    def _call(prompt: str, **kwargs) -> str:
        return client.generate_text(prompt, **kwargs).text

    return run_recommend(user_profile, products, query, _call, max_retries=max_retries, llm_config=llm_config)
