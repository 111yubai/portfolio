"""Provider 抽象 + 具体 provider（DeepSeek / Qwen / text-embedding-v3 / keyword 兜底）+ 可编程 Mock。"""
from __future__ import annotations

import hashlib
import math
from typing import Callable, Optional

from .types import LLMError


def _tokenize(text: str) -> list:
    """简单切词（英文 alnum + 中文 bigram），供 keyword 兜底 embedding 用。"""
    import re
    text = text or ""
    tokens = re.findall(r"[a-zA-Z0-9]+", text.lower())
    cjk = "".join(re.findall(r"[一-鿿]", text))
    for i in range(len(cjk) - 1):
        tokens.append(cjk[i:i + 2])
    return tokens


class BaseProvider:
    capability: str = "text"      # text / embedding / vision
    name: str = "base"
    default_model: str = ""
    price_per_1k: float = 0.0    # 每 1k token 单价（美元），计费用

    def __init__(self, model: str | None = None, base_url: str | None = None, api_key: str | None = None):
        self.model = model or self.default_model
        self.base_url = base_url
        self.api_key = api_key

    def call(self, payload: dict) -> dict:
        raise NotImplementedError

    def _estimate_cost(self, tokens: int) -> float:
        return round(tokens * self.price_per_1k / 1000, 6)

    def _http(self, endpoint: str, payload: dict, timeout: float = 10.0) -> dict:
        if not self.api_key:
            raise LLMError(f"{self.name} 未配置 API key", retryable=False)
        import requests  # 惰性导入
        try:
            resp = requests.post(
                f"{self.base_url}{endpoint}",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=payload, timeout=timeout,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.Timeout as e:
            raise LLMError(f"{self.name} 超时", retryable=True) from e
        except requests.exceptions.RequestException as e:
            raise LLMError(f"{self.name} 请求失败：{e}", retryable=True) from e

    def _chat_body(self, payload: dict) -> dict:
        """构建 OpenAI 兼容 chat/completions 请求体，透传 temperature/max_tokens/response_format 等。"""
        body = {"model": self.model, "messages": [{"role": "user", "content": payload["prompt"]}]}
        for key in ("temperature", "max_tokens", "response_format", "top_p", "stream"):
            if key in payload:
                body[key] = payload[key]
        return body

    def _vision_body(self, payload: dict) -> dict:
        """构建 OpenAI 兼容多模态 chat/completions 请求体（text + image_url）。"""
        content: list = [{"type": "text", "text": payload.get("prompt", "")}]
        image = payload.get("image")
        if image:
            url = image if str(image).startswith(("data:", "http://", "https://")) else f"data:image/jpeg;base64,{image}"
            content.append({"type": "image_url", "image_url": {"url": url}})
        body = {"model": self.model, "messages": [{"role": "user", "content": content}]}
        for key in ("temperature", "max_tokens", "response_format", "top_p"):
            if key in payload:
                body[key] = payload[key]
        return body


class DeepSeekProvider(BaseProvider):
    """文本链主 provider：deepseek-chat。"""
    capability = "text"
    name = "deepseek"
    default_model = "deepseek-chat"
    price_per_1k = 0.001

    def call(self, payload: dict) -> dict:
        data = self._http("/chat/completions", self._chat_body(payload))
        return {
            "text": data["choices"][0]["message"]["content"],
            "tokens": data.get("usage", {}).get("total_tokens", 0),
            "cost": self._estimate_cost(data.get("usage", {}).get("total_tokens", 0)),
        }


class QwenProvider(BaseProvider):
    """文本链备选 provider：qwen-plus。"""
    capability = "text"
    name = "qwen"
    default_model = "qwen-plus"
    price_per_1k = 0.002

    def call(self, payload: dict) -> dict:
        data = self._http("/chat/completions", self._chat_body(payload))
        return {
            "text": data["choices"][0]["message"]["content"],
            "tokens": data.get("usage", {}).get("total_tokens", 0),
            "cost": self._estimate_cost(data.get("usage", {}).get("total_tokens", 0)),
        }


class MimoVLMProvider(BaseProvider):
    """视觉链主 provider：mimo-v2.5。"""
    capability = "vision"
    name = "mimo"
    default_model = "mimo-v2.5"
    price_per_1k = 0.01

    def call(self, payload: dict) -> dict:
        data = self._http("/chat/completions", self._vision_body(payload))
        return {
            "text": data["choices"][0]["message"]["content"],
            "tokens": data.get("usage", {}).get("total_tokens", 0),
            "cost": self._estimate_cost(data.get("usage", {}).get("total_tokens", 0)),
        }


class GlmVLMProvider(BaseProvider):
    """视觉链备选 provider：glm-4v。"""
    capability = "vision"
    name = "glm-4v"
    default_model = "glm-4v"
    price_per_1k = 0.015

    def call(self, payload: dict) -> dict:
        data = self._http("/chat/completions", self._vision_body(payload))
        return {
            "text": data["choices"][0]["message"]["content"],
            "tokens": data.get("usage", {}).get("total_tokens", 0),
            "cost": self._estimate_cost(data.get("usage", {}).get("total_tokens", 0)),
        }


class TextEmbeddingProvider(BaseProvider):
    """嵌入链主 provider：text-embedding-v3。"""
    capability = "embedding"
    name = "text-embedding-v3"
    default_model = "text-embedding-v3"
    price_per_1k = 0.0005

    def call(self, payload: dict) -> dict:
        data = self._http("/embeddings", {"model": self.model, "input": payload["text"]})
        return {
            "text": data["data"][0]["embedding"],
            "tokens": data.get("usage", {}).get("total_tokens", 0),
            "cost": self._estimate_cost(data.get("usage", {}).get("total_tokens", 0)),
        }


class KeywordEmbeddingProvider(BaseProvider):
    """嵌入链兜底 provider：本地关键词哈希向量，无需 API key，永不失败。"""
    capability = "embedding"
    name = "keyword"
    default_model = "keyword-fallback"
    price_per_1k = 0.0

    def __init__(self, dimension: int = 1024):
        super().__init__(model=self.default_model, api_key="local")
        self.dimension = dimension

    def call(self, payload: dict) -> dict:
        text = payload.get("text", "")
        vec = [0.0] * self.dimension
        for tok in _tokenize(text):
            idx = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16) % self.dimension
            vec[idx] += 1.0
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0:
            vec = [x / norm for x in vec]
        return {"text": vec, "tokens": 0, "cost": 0.0}


class MockProvider(BaseProvider):
    """可编程 provider（测试/演示用）：responder(call_index, payload) -> dict 或 raise LLMError。"""
    def __init__(self, name: str, capability: str = "text", responder: Optional[Callable] = None):
        super().__init__(model=name)
        self.name = name
        self.capability = capability
        self.responder = responder
        self.calls = 0

    def call(self, payload: dict) -> dict:
        self.calls += 1
        if self.responder is None:
            return {"text": f"{self.name}-result", "tokens": 1, "cost": 0.001}
        return self.responder(self.calls, payload)
