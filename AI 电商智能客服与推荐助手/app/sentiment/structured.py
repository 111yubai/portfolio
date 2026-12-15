"""评价情感分类结构化输出编排：组提示词 → 调 LLM → 解析 → 校验 → 重试 → 兜底。

复用通用引擎 ``app.llm.structured.run_structured``；本模块只负责提示词组装与专用 LLM 配置。
"""
from __future__ import annotations

from typing import Callable, Optional

from ..llm.structured import StructuredResult, run_structured
from .prompts import build_system_prompt, build_user_prompt
from .schema import SentimentOutput

# LLM 调用签名：llm_call(prompt, **llm_kwargs) -> str；硬失败（全 provider 失败）可抛异常。
LLMCall = Callable[..., str]

DEFAULT_LLM_CONFIG: dict = {
    "temperature": 0.3,
    "response_format": {"type": "json_object"},
    "max_tokens": 500,
}

# 别名（语义化命名）
SentimentResult = StructuredResult

__all__ = [
    "DEFAULT_LLM_CONFIG",
    "LLMCall",
    "SentimentResult",
    "run_sentiment",
    "sentiment_with_client",
]


def run_sentiment(
    text: str,
    llm_call: LLMCall,
    *,
    max_retries: int = 2,
    llm_config: Optional[dict] = None,
) -> SentimentResult:
    """单次评价情感分类结构化输出（含重试 + 兜底）。"""
    config = dict(DEFAULT_LLM_CONFIG)
    if llm_config:
        config.update(llm_config)

    return run_structured(
        system_prompt=build_system_prompt(),
        user_prompt=build_user_prompt(text=text),
        model=SentimentOutput,
        llm_call=llm_call,
        llm_config=config,
        max_retries=max_retries,
    )


def sentiment_with_client(
    text: str,
    client,
    *,
    max_retries: int = 2,
    llm_config: Optional[dict] = None,
) -> SentimentResult:
    """对接 ``app.llm.LLMClient`` 的便捷入口（``generate_text`` 返回 LLMResult）。"""
    def _call(prompt: str, **kwargs) -> str:
        return client.generate_text(prompt, **kwargs).text

    return run_sentiment(text, _call, max_retries=max_retries, llm_config=llm_config)
