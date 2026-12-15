"""LLM Provider 封装层测试：统一入口 / 故障切换 / 分链独立 / 重试 / 全失败 / 缓存 / 限流。"""
from __future__ import annotations

import pytest

from app.llm import (
    KeywordEmbeddingProvider,
    LLMClient,
    LLMError,
    MockProvider,
    RateLimiter,
    TTLCache,
)


def _ok(name):
    def r(i, payload):
        return {"text": f"{name}-result", "tokens": 10, "cost": 0.001}
    return r


def _fail(msg="mock 失败", retryable=True):
    def r(i, payload):
        raise LLMError(msg, retryable=retryable)
    return r


# ---------- 正常调用：auto → 主 provider ----------

def test_normal_call_auto():
    main = MockProvider("deepseek", "text", _ok("deepseek"))
    backup = MockProvider("qwen", "text", _ok("qwen"))
    client = LLMClient({"text": [main, backup], "embedding": []})
    r = client.generate_text("你好")
    assert r.provider == "deepseek"  # 主 provider
    assert r.text == "deepseek-result"
    assert main.calls == 1 and backup.calls == 0


# ---------- 故障切换：主失败 → 备选 ----------

def test_failover_to_backup():
    main = MockProvider("deepseek", "text", _fail(retryable=False))  # 不可重试 → 立即切换
    backup = MockProvider("qwen", "text", _ok("qwen"))
    client = LLMClient({"text": [main, backup], "embedding": []}, max_retries=1)
    r = client.generate_text("你好")
    assert r.provider == "qwen"
    assert main.calls == 1 and backup.calls == 1


# ---------- 分链独立：文本链失败只换文本链，不碰嵌入链 ----------

def test_chain_independence():
    text_main = MockProvider("deepseek", "text", _fail(retryable=False))
    text_backup = MockProvider("qwen", "text", _ok("qwen"))
    embed = MockProvider("text-embedding-v3", "embedding", _ok("embed"))
    client = LLMClient({"text": [text_main, text_backup], "embedding": [embed]}, max_retries=1)
    r = client.generate_text("你好")
    assert r.provider == "qwen"  # 链内切换
    assert embed.calls == 0       # 未跨链切换到嵌入链


# ---------- 重试：偶发失败 → 重试后成功 ----------

def test_retry_then_success():
    def flaky(i, payload):
        if i < 3:
            raise LLMError("临时网络抖动", retryable=True)
        return {"text": "ok", "tokens": 1, "cost": 0.0}

    p = MockProvider("deepseek", "text", flaky)
    client = LLMClient({"text": [p], "embedding": []}, max_retries=3, backoff_base=0.01)
    r = client.generate_text("x")
    assert r.text == "ok"
    assert p.calls == 3  # 前 2 次失败重试，第 3 次成功


# ---------- 全失败 → 明确错误 ----------

def test_all_fail_raises():
    p1 = MockProvider("deepseek", "text", _fail(retryable=False))
    p2 = MockProvider("qwen", "text", _fail(retryable=False))
    client = LLMClient({"text": [p1, p2], "embedding": []}, max_retries=2)
    with pytest.raises(LLMError) as e:
        client.generate_text("x")
    assert "所有 provider" in str(e.value)


# ---------- 缓存：相同请求命中缓存不调 API ----------

def test_cache_hit():
    p = MockProvider("deepseek", "text", _ok("deepseek"))
    client = LLMClient({"text": [p], "embedding": []}, cache=TTLCache(ttl=300))
    r1 = client.generate_text("你好")
    assert r1.cached is False and p.calls == 1
    r2 = client.generate_text("你好")
    assert r2.cached is True
    assert p.calls == 1  # 未再调 API


# ---------- 限流：超频拦截 ----------

def test_rate_limit_blocks():
    p = MockProvider("deepseek", "text", _ok("deepseek"))
    client = LLMClient({"text": [p], "embedding": []}, rate_limiter=RateLimiter(limit=2, window=60))
    client.generate_text("a")
    client.generate_text("b")
    with pytest.raises(LLMError) as e:
        client.generate_text("c")
    assert "限流" in str(e.value)


# ---------- 指定 provider / 嵌入兜底 ----------

def test_specific_provider():
    p1 = MockProvider("deepseek", "text", _ok("deepseek"))
    p2 = MockProvider("qwen", "text", _ok("qwen"))
    client = LLMClient({"text": [p1, p2], "embedding": []}, max_retries=1)
    r = client.generate_text("x", provider="qwen")
    assert r.provider == "qwen"
    assert p1.calls == 0


def test_embed_keyword_fallback():
    embed_main = MockProvider("text-embedding-v3", "embedding", _fail(retryable=False))
    keyword = KeywordEmbeddingProvider(dimension=64)
    client = LLMClient({"text": [], "embedding": [embed_main, keyword]}, max_retries=1)
    r = client.embed("你好")
    assert r.provider == "keyword"  # 嵌入链兜底
    assert len(r.text) == 64
