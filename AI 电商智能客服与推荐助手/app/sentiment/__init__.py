"""评价情感分类：运行时提示词 + LLM 结构化输出 + 校验兜底。"""
from .prompts import build_system_prompt, build_user_prompt
from .schema import (
    SENTIMENT_LABELS,
    ReviewEntity,
    SentimentLabel,
    SentimentOutput,
    output_json_schema,
)
from .structured import (
    DEFAULT_LLM_CONFIG,
    SentimentResult,
    run_sentiment,
    sentiment_with_client,
)

__all__ = [
    "DEFAULT_LLM_CONFIG",
    "SENTIMENT_LABELS",
    "ReviewEntity",
    "SentimentLabel",
    "SentimentOutput",
    "SentimentResult",
    "build_system_prompt",
    "build_user_prompt",
    "output_json_schema",
    "run_sentiment",
    "sentiment_with_client",
]
