"""从 .env 读取 provider 配置并构建 LLMClient。

Provider 链（按能力分组，独立降级，禁止跨链切换）：
- 文本链：deepseek-chat → qwen-plus
- 嵌入链：text-embedding-v3 → keyword 兜底
- 视觉链：产品专属文件补充
"""
from __future__ import annotations

import os

from ..observability import metrics
from .cache import TTLCache
from .client import LLMClient
from .providers import (
    DeepSeekProvider,
    GlmVLMProvider,
    KeywordEmbeddingProvider,
    MimoVLMProvider,
    QwenProvider,
    TextEmbeddingProvider,
)
from .ratelimit import RateLimiter


def build_client() -> LLMClient:
    text_chain = [
        DeepSeekProvider(
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
            api_key=os.getenv("DEEPSEEK_API_KEY"),
        ),
        QwenProvider(
            model=os.getenv("QWEN_MODEL", "qwen-plus"),
            base_url=os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            api_key=os.getenv("QWEN_API_KEY"),
        ),
    ]
    embed_chain = [
        TextEmbeddingProvider(
            model=os.getenv("TEXT_EMBEDDING_MODEL", "text-embedding-v3"),
            base_url=os.getenv("TEXT_EMBEDDING_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            api_key=os.getenv("TEXT_EMBEDDING_API_KEY"),
        ),
        KeywordEmbeddingProvider(dimension=int(os.getenv("EMBEDDING_DIMENSION", "1024"))),
    ]
    vision_chain = [
        MimoVLMProvider(
            model=os.getenv("MIMO_VLM_MODEL", "mimo-v2.5"),
            base_url=os.getenv("MIMO_VLM_BASE_URL", "https://api.xiaomi.com/v1"),
            api_key=os.getenv("MIMO_VLM_API_KEY"),
        ),
        GlmVLMProvider(
            model=os.getenv("GLM4V_MODEL", "glm-4v"),
            base_url=os.getenv("GLM4V_BASE_URL", "https://open.bigmodel.cn/api/paas/v4"),
            api_key=os.getenv("GLM4V_API_KEY"),
        ),
    ]
    chains = {"text": text_chain, "embedding": embed_chain, "vision": vision_chain}

    return LLMClient(
        chains=chains,
        cache=TTLCache(ttl=int(os.getenv("LLM_CACHE_TTL", "300"))),
        rate_limiter=RateLimiter(limit=int(os.getenv("LLM_RATE_LIMIT", "40")), window=60.0),
        max_retries=int(os.getenv("LLM_MAX_RETRIES", "3")),
        backoff_base=float(os.getenv("LLM_BACKOFF_BASE", "1.0")),
        metrics=metrics,
        cost_limit=float(os.getenv("LLM_COST_LIMIT", "50")),
    )
