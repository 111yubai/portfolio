"""评价情感分类结构化输出测试：解析 / 字段校验 / 枚举 / 重试 / 兜底。"""
from __future__ import annotations

import json

import pytest

from app.llm import LLMClient, LLMError, MockProvider, extract_json
from app.sentiment import (
    SENTIMENT_LABELS,
    SentimentOutput,
    build_system_prompt,
    output_json_schema,
    run_sentiment,
    sentiment_with_client,
)

TEXT = "物流很快，客服态度也好。"
VALID_OUTPUT = {
    "sentiment": "positive",
    "confidence": 0.9,
    "entities": [{"name": "物流", "sentiment": "positive", "confidence": 0.95}],
}


def _fake(*responses):
    """脚本化 LLM：每次调用弹出一个响应；异常则抛出；并记录 (prompt, kwargs)。"""
    calls = []
    queue = list(responses)

    def call(prompt, **kwargs):
        calls.append({"prompt": prompt, "kwargs": kwargs})
        if not queue:
            raise AssertionError("fake LLM 响应已耗尽")
        resp = queue.pop(0)
        if isinstance(resp, Exception):
            raise resp
        return resp

    call.calls = calls
    return call


# ---------- 正常 / 格式 ----------

def test_normal_valid_output():
    llm = _fake(json.dumps(VALID_OUTPUT))
    r = run_sentiment(TEXT, llm)
    assert r.ok
    assert r.attempts == 1
    assert r.data["sentiment"] == "positive"
    assert r.data["confidence"] == 0.9
    assert r.data["entities"][0]["name"] == "物流"
    # 输出本身符合 schema
    SentimentOutput.model_validate(r.data)


def test_schema_single_source_and_enum():
    # schema 的 sentiment 枚举 == SENTIMENT_LABELS（单一来源）
    props = output_json_schema()["$defs"]["SentimentLabel"]["enum"]
    assert props == SENTIMENT_LABELS == ["positive", "negative", "neutral"]
    # 提示词注入 schema + 枚举
    system = build_system_prompt()
    assert "sentiment" in system and "entities" in system
    assert "positive" in system and "neutral" in system
    assert "情感分析官" in system


def test_variable_substituted():
    llm = _fake(json.dumps(VALID_OUTPUT))
    run_sentiment(TEXT, llm)
    prompt = llm.calls[0]["prompt"]
    assert TEXT in prompt
    assert "{text}" not in prompt


# ---------- 非法 JSON / 空输出 ----------

def test_invalid_json_retry_then_success():
    llm = _fake("这不是JSON", json.dumps(VALID_OUTPUT))
    r = run_sentiment(TEXT, llm)
    assert r.ok and r.attempts == 2
    assert "未通过校验" in llm.calls[1]["prompt"]  # 错误喂回


def test_empty_output_fallback():
    llm = _fake("", "", "")
    r = run_sentiment(TEXT, llm)
    assert r.status == "needs_human"
    assert r.attempts == 3
    assert r.error


# ---------- 缺字段 / 类型 / 范围 / 枚举非法 ----------

def test_missing_field_blocks():
    missing_confidence = {"sentiment": "positive", "entities": []}
    llm = _fake(json.dumps(missing_confidence), json.dumps(missing_confidence), json.dumps(missing_confidence))
    r = run_sentiment(TEXT, llm)
    assert r.status == "needs_human"
    assert r.attempts == 3
    assert "confidence" in r.error


def test_invalid_enum_blocked():
    bad_sentiment = {"sentiment": "mixed", "confidence": 0.9, "entities": []}
    llm = _fake(json.dumps(bad_sentiment), json.dumps(bad_sentiment), json.dumps(bad_sentiment))
    r = run_sentiment(TEXT, llm)
    assert r.status == "needs_human"
    assert "sentiment" in r.error


def test_confidence_out_of_range_blocked():
    bad_conf = {"sentiment": "positive", "confidence": 1.5, "entities": []}
    llm = _fake(json.dumps(bad_conf), json.dumps(bad_conf), json.dumps(bad_conf))
    r = run_sentiment(TEXT, llm)
    assert r.status == "needs_human"
    assert "confidence" in r.error


def test_entity_invalid_enum_blocked():
    bad_entity = {
        "sentiment": "positive",
        "confidence": 0.9,
        "entities": [{"name": "物流", "sentiment": "开心", "confidence": 0.9}],
    }
    llm = _fake(json.dumps(bad_entity), json.dumps(bad_entity), json.dumps(bad_entity))
    r = run_sentiment(TEXT, llm)
    assert r.status == "needs_human"
    assert "sentiment" in r.error


# ---------- 重试耗尽 / LLM 硬失败 ----------

def test_retry_exhausted_needs_human():
    llm = _fake("坏输出", "还是坏", "依旧坏")
    r = run_sentiment(TEXT, llm)
    assert r.status == "needs_human"
    assert r.attempts == 3  # 1 次初始 + 2 次重试
    assert r.error and r.data is None


def test_llm_hard_failure_failed():
    llm = _fake(LLMError("所有 provider 均失败", retryable=False))
    r = run_sentiment(TEXT, llm)
    assert r.status == "failed"
    assert "LLM 调用失败" in r.error


# ---------- LLM 配置透传 / 与 LLMClient 集成 ----------

def test_llm_config_passed():
    llm = _fake(json.dumps(VALID_OUTPUT))
    run_sentiment(TEXT, llm)
    kwargs = llm.calls[0]["kwargs"]
    assert kwargs["temperature"] == 0.3
    assert kwargs["response_format"] == {"type": "json_object"}
    assert kwargs["max_tokens"] == 500


def test_sentiment_with_llm_client():
    def responder(i, payload):
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["max_tokens"] == 500
        return {"text": json.dumps(VALID_OUTPUT), "tokens": 10, "cost": 0.001}

    client = LLMClient({"text": [MockProvider("deepseek", "text", responder)], "embedding": []})
    r = sentiment_with_client(TEXT, client)
    assert r.ok


# ---------- extract_json（共享引擎）兜底 ----------

def test_extract_json_markdown_fence():
    assert extract_json('```json\n{"sentiment": "neutral", "confidence": 0.5, "entities": []}\n```') == {
        "sentiment": "neutral", "confidence": 0.5, "entities": []
    }


def test_extract_json_invalid_raises():
    with pytest.raises(ValueError):
        extract_json("完全没有JSON")
