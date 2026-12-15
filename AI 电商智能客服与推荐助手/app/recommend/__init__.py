"""商品推荐：运行时提示词 + LLM 结构化输出 + 校验兜底。"""
from .prompts import build_system_prompt, build_user_prompt
from .schema import (
    EXCLUDE_REASONS,
    ExcludeReason,
    ExcludedItem,
    RecommendationItem,
    RecommendOutput,
    cross_check,
    output_json_schema,
)
from .structured import (
    DEFAULT_LLM_CONFIG,
    RecommendResult,
    extract_json,
    recommend_with_client,
    run_recommend,
)

__all__ = [
    "DEFAULT_LLM_CONFIG",
    "EXCLUDE_REASONS",
    "ExcludeReason",
    "ExcludedItem",
    "RecommendationItem",
    "RecommendOutput",
    "RecommendResult",
    "build_system_prompt",
    "build_user_prompt",
    "cross_check",
    "extract_json",
    "output_json_schema",
    "recommend_with_client",
    "run_recommend",
]
