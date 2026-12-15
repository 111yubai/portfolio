"""LLM Provider 封装层：统一入口 + 按能力分链 + 故障切换/重试/缓存/限流 + 结构化输出引擎。"""
from .cache import TTLCache
from .client import LLMClient
from .config import build_client
from .context import ContextManager
from .prompting import PROMPTS_DIR, load_prompt, render_template
from .providers import (
    BaseProvider,
    DeepSeekProvider,
    GlmVLMProvider,
    KeywordEmbeddingProvider,
    MimoVLMProvider,
    MockProvider,
    QwenProvider,
    TextEmbeddingProvider,
)
from .ratelimit import RateLimiter
from .structured import StructuredResult, extract_json, run_structured
from .types import LLMError, LLMResult

_default_client: LLMClient | None = None


def _get_default() -> LLMClient:
    global _default_client
    if _default_client is None:
        _default_client = build_client()
    return _default_client


def generate_text(prompt: str, provider: str = "auto", **kwargs) -> LLMResult:
    return _get_default().generate_text(prompt, provider=provider, **kwargs)


def embed(text: str, provider: str = "auto", **kwargs) -> LLMResult:
    return _get_default().embed(text, provider=provider, **kwargs)


__all__ = [
    "BaseProvider",
    "ContextManager",
    "DeepSeekProvider",
    "GlmVLMProvider",
    "KeywordEmbeddingProvider",
    "LLMClient",
    "LLMError",
    "LLMResult",
    "MimoVLMProvider",
    "MockProvider",
    "PROMPTS_DIR",
    "QwenProvider",
    "RateLimiter",
    "StructuredResult",
    "TTLCache",
    "TextEmbeddingProvider",
    "build_client",
    "embed",
    "extract_json",
    "generate_text",
    "load_prompt",
    "render_template",
    "run_structured",
]
