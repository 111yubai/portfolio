"""Embedding provider 抽象与实现。

- EmbeddingProvider：接口（dimension / name / embed）
- DeterministicEmbedding：确定性假实现（测试/无 key 兜底），token 哈希到维度桶
- HttpEmbedding：text-embedding-v3（OpenAI 兼容接口），无 key/超时 → EmbeddingError
"""
from __future__ import annotations

import hashlib
import math
import os
from typing import List, Protocol


class EmbeddingError(Exception):
    """embedding 失败（超时/无 key/接口错误），调用方据此降级，禁止裸抛。"""


class EmbeddingProvider(Protocol):
    name: str
    dimension: int

    def embed(self, texts: List[str]) -> List[List[float]]:
        """返回与 texts 等长的向量列表，失败抛 EmbeddingError。"""
        ...


def _l2(vec: List[float]) -> List[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm > 0 else vec


class DeterministicEmbedding:
    """确定性 embedding：同一文本永远同一向量；共享 token 的文本相似度高。

    用于测试与无 embedding 服务时的关键词级降级，维度可配置。
    """

    def __init__(self, dimension: int = 1024, name: str = "deterministic"):
        self.dimension = dimension
        self.name = name

    def embed(self, texts: List[str]) -> List[List[float]]:
        from .textutil import tokenize

        out: List[List[float]] = []
        for text in texts:
            vec = [0.0] * self.dimension
            for tok in tokenize(text):
                h = hashlib.sha256(tok.encode("utf-8")).digest()
                idx = int.from_bytes(h[:4], "big") % self.dimension
                vec[idx] += 1.0
            out.append(_l2(vec))
        return out


class HttpEmbedding:
    """text-embedding-v3（OpenAI 兼容 /v1/embeddings）。

    无 API key、请求超时、非 200 一律抛 EmbeddingError。
    """

    def __init__(
        self,
        model: str = "text-embedding-v3",
        dimension: int = 1024,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 10.0,
    ):
        self.name = model
        self.dimension = dimension
        self.api_key = api_key or os.getenv("EMBEDDING_API_KEY")
        self.base_url = (base_url or os.getenv("EMBEDDING_BASE_URL") or "https://dashscope.aliyuncs.com/compatible-mode/v1").rstrip("/")
        self.timeout = timeout

    def embed(self, texts: List[str]) -> List[List[float]]:
        if not self.api_key:
            raise EmbeddingError("embedding API key 未配置")
        try:
            import requests  # 惰性导入，避免无网络环境下的强依赖
        except ImportError as e:
            raise EmbeddingError(f"缺少 requests 依赖：{e}") from e
        try:
            resp = requests.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.name, "input": texts, "dimensions": self.dimension},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            vectors = [item["embedding"] for item in data["data"]]
            if vectors and len(vectors[0]) != self.dimension:
                raise EmbeddingError(f"embedding 维度不匹配：期望 {self.dimension}，实得 {len(vectors[0])}")
            return vectors
        except requests.exceptions.Timeout as e:
            raise EmbeddingError(f"embedding API 超时（>{self.timeout}s）") from e
        except requests.exceptions.RequestException as e:
            raise EmbeddingError(f"embedding API 请求失败：{e}") from e
