"""LLMClient：按能力分链 + 链内故障切换 + 指数退避重试 + 缓存 + 限流（四件套共享）。"""
from __future__ import annotations

import json
import time
from dataclasses import replace
from typing import Dict, List, Optional

from .cache import TTLCache
from .providers import BaseProvider
from .ratelimit import RateLimiter
from .types import LLMError, LLMResult


class LLMClient:
    def __init__(
        self,
        chains: Dict[str, List[BaseProvider]],
        cache: Optional[TTLCache] = None,
        rate_limiter: Optional[RateLimiter] = None,
        max_retries: int = 3,
        backoff_base: float = 1.0,
        metrics=None,
        cost_limit: float = 0.0,
    ):
        self.chains = chains
        self.cache = cache
        self.rate_limiter = rate_limiter
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.metrics = metrics  # 可选：MetricsCollector（record_llm_call 接口）
        self.cost_limit = cost_limit  # 单日成本硬上限（0=禁用熔断）

    # ---------- 统一入口（上层不感知具体 provider） ----------
    def generate_text(self, prompt: str, provider: str = "auto", **kwargs) -> LLMResult:
        return self._run("text", {"prompt": prompt, **kwargs}, provider)

    def embed(self, text: str, provider: str = "auto", **kwargs) -> LLMResult:
        return self._run("embedding", {"text": text, **kwargs}, provider)

    def generate_vision(self, prompt: str, image: str, provider: str = "auto", **kwargs) -> LLMResult:
        return self._run("vision", {"prompt": prompt, "image": image, **kwargs}, provider)

    # ---------- 核心编排 ----------
    def _cache_key(self, capability: str, payload: dict, provider: str):
        base = json.dumps(payload, sort_keys=True, default=str)
        return (capability, base) if provider == "auto" else (capability, provider, base)

    def _select_chain(self, capability: str, provider: str) -> List[BaseProvider]:
        chain = self.chains.get(capability, [])
        if not chain:
            raise LLMError(f"无 {capability} 能力链", retryable=False)
        if provider == "auto":
            return list(chain)
        for p in chain:
            if p.name == provider or p.model == provider:
                return [p]
        raise LLMError(f"provider '{provider}' 不在 {capability} 链内", retryable=False)

    def _run(self, capability: str, payload: dict, provider: str) -> LLMResult:
        key = self._cache_key(capability, payload, provider)
        # 1. 缓存命中 → 不调 API
        if self.cache is not None:
            cached = self.cache.get(key)
            if cached is not None:
                return replace(cached, cached=True)

        # 2. 成本熔断：累计成本超上限 → 停止调用 LLM（不硬打 API，交上层兜底/通知人工）
        if self.metrics is not None and self.cost_limit > 0:
            snap = self.metrics.snapshot()
            if snap["total_cost"] > self.cost_limit:
                raise LLMError(
                    f"成本熔断：累计成本 {snap['total_cost']} 超过单日上限 {self.cost_limit}",
                    retryable=False,
                )

        # 3. 链内逐个 provider，逐个重试（禁止跨链切换）
        chain = self._select_chain(capability, provider)
        last_error: Optional[LLMError] = None
        for p in chain:
            for attempt in range(1, self.max_retries + 1):
                # 3. 限流：超限报错，不硬打爆 API
                if self.rate_limiter is not None and not self.rate_limiter.acquire():
                    raise LLMError("限流：请求过于频繁，请稍后重试", retryable=False)
                start = time.perf_counter()
                try:
                    result = p.call(payload)
                    llm_result = LLMResult(
                        text=result.get("text") if result.get("text") is not None else result.get("embedding"),
                        provider=p.name, model=p.model,
                        tokens=result.get("tokens", 0), cost=result.get("cost", 0.0),
                    )
                    if self.cache is not None:
                        self.cache.set(key, llm_result)
                    self._record_metrics(p.name, llm_result.tokens, llm_result.cost, start)
                    return llm_result
                except LLMError as e:
                    last_error = e
                    self._record_metrics(p.name, 0, 0.0, start, error=str(e))
                    if not e.retryable:
                        break  # 不可重试（无 key/参数错）→ 换下一个 provider
                    if attempt < self.max_retries:
                        time.sleep(self.backoff_base ** (attempt - 1))  # 指数退避
                        continue
                    # 重试耗尽 → 换下一个 provider
        raise LLMError(f"所有 provider 均失败（{capability} 链）：{last_error}")

    def _record_metrics(self, provider: str, tokens: int, cost: float, start: float, error=None) -> None:
        """可观测性钩子：每次 LLM 调用记录 provider/tokens/耗时/成本（可选）。"""
        if self.metrics is None:
            return
        try:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            self.metrics.record_llm_call(provider, tokens=tokens, cost=cost,
                                         latency_ms=latency_ms, error=error)
        except Exception:
            pass  # 监控失败不影响主流程
