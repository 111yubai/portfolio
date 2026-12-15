"""LLM 统一返回结构与错误。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class LLMResult:
    """统一返回结构 {text, provider, tokens, cost}，便于监控。embed 时 text 存向量。"""
    text: Any = None
    provider: str = ""
    model: str = ""
    tokens: int = 0
    cost: float = 0.0
    cached: bool = False  # 是否命中缓存（未调 API）

    def to_dict(self) -> dict:
        return {
            "text": self.text, "provider": self.provider, "model": self.model,
            "tokens": self.tokens, "cost": self.cost, "cached": self.cached,
        }


class LLMError(Exception):
    """LLM 调用错误。retryable=True 表示可重试（超时/网络抖动/5xx），False 表示不可重试（无 key/参数错）。"""

    def __init__(self, message: str, retryable: bool = True):
        self.message = message
        self.retryable = retryable
        super().__init__(message)
