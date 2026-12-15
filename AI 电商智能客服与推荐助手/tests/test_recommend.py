"""商品推荐结构化输出测试：schema 单一来源 / 提示词渲染 / 解析 / 校验 / 重试 / 兜底。"""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.llm import LLMClient, LLMError, MockProvider
from app.recommend import (
    DEFAULT_LLM_CONFIG,
    EXCLUDE_REASONS,
    ExcludeReason,
    RecommendOutput,
    build_system_prompt,
    build_user_prompt,
    cross_check,
    extract_json,
    output_json_schema,
    recommend_with_client,
    run_recommend,
)

PROFILE = {"user_id": "u1", "tags": ["数码爱好者", "降噪", "蓝牙"],
           "preferences": ["蓝牙耳机", "降噪"], "allergies": []}
PRODUCTS = [
    {"product_id": "p1", "name": "降噪蓝牙耳机 Pro", "price": 399.0, "stock": 20,
     "sales_count": 1200, "tags": ["蓝牙", "降噪"]},
    {"product_id": "p2", "name": "降噪蓝牙耳机 Lite", "price": 199.0, "stock": 0,
     "sales_count": 800, "tags": ["蓝牙", "降噪"]},
]
QUERY = "推荐一款降噪蓝牙耳机"

VALID_OUTPUT = {
    "recommendations": [
        {"product_id": "p1", "name": "降噪蓝牙耳机 Pro", "price": 399.0, "stock": 20,
         "score": 0.85, "reason": "命中蓝牙与降噪偏好", "matched_tags": ["蓝牙", "降噪"]}
    ],
    "excluded": [
        {"product_id": "p2", "name": "降噪蓝牙耳机 Lite", "exclude_reason": "out_of_stock"}
    ],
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


# ---------- 正常 / 格式 / 枚举 ----------

def test_normal_valid_output():
    llm = _fake(json.dumps(VALID_OUTPUT))
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.ok
    assert r.attempts == 1
    assert r.data["recommendations"][0]["product_id"] == "p1"
    # 输出本身符合 schema（可再次通过校验）
    RecommendOutput.model_validate(r.data)


def test_format_valid_json_and_enum():
    llm = _fake(json.dumps(VALID_OUTPUT))
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.ok
    assert r.data["excluded"][0]["exclude_reason"] == "out_of_stock"
    assert r.data["excluded"][0]["exclude_reason"] in EXCLUDE_REASONS


# ---------- 领域规则：库存 = 0 强制剔除 ----------

def test_stock_zero_forced_excluded_unit():
    out = RecommendOutput(
        recommendations=[
            {"product_id": "p2", "name": "降噪蓝牙耳机 Lite", "price": 199.0, "stock": 0,
             "score": 0.9, "reason": "x", "matched_tags": []}
        ],
        excluded=[],
    )
    errs = cross_check(out, PRODUCTS)
    assert any("库存为 0" in e for e in errs)


def test_stock_zero_retry_then_correct():
    bad = {
        "recommendations": [
            {"product_id": "p2", "name": "降噪蓝牙耳机 Lite", "price": 199.0, "stock": 0,
             "score": 0.9, "reason": "x", "matched_tags": ["蓝牙"]}
        ],
        "excluded": [],
    }
    llm = _fake(json.dumps(bad), json.dumps(VALID_OUTPUT))
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.ok and r.attempts == 2
    # 第二次调用 prompt 应包含上一次的校验错误反馈
    assert "库存为 0" in llm.calls[1]["prompt"]


# ---------- 变量替换 ----------

def test_variables_substituted():
    llm = _fake(json.dumps(VALID_OUTPUT))
    run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    prompt = llm.calls[0]["prompt"]
    assert "数码爱好者" in prompt                 # 来自 user_profile
    assert "降噪蓝牙耳机 Pro" in prompt           # 来自 product_json
    assert QUERY in prompt                        # 来自 query
    assert "{user_profile}" not in prompt
    assert "{product_json}" not in prompt
    assert "{query}" not in prompt


def test_prompt_contains_schema_and_enum():
    system = build_system_prompt()
    assert "recommendations" in system and "excluded" in system  # schema 注入
    assert "out_of_stock" in system                              # 枚举注入
    assert "推荐官" in system                                    # 人设
    # schema 单一来源：schema 的 exclude_reason 枚举 == EXCLUDE_REASONS
    props = output_json_schema()["$defs"]["ExcludeReason"]["enum"]
    assert props == EXCLUDE_REASONS


# ---------- 非法 JSON / 空输出 ----------

def test_invalid_json_retry_then_success():
    llm = _fake("这不是JSON", json.dumps(VALID_OUTPUT))
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.ok and r.attempts == 2
    assert "未通过校验" in llm.calls[1]["prompt"]  # 错误喂回


def test_empty_output_fallback():
    llm = _fake("", "", "")
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.status == "needs_human"
    assert r.attempts == 3
    assert r.error


# ---------- 缺字段 / 类型 / 枚举非法 ----------

def test_missing_field_blocks():
    missing_name = {
        "recommendations": [
            {"product_id": "p1", "price": 399.0, "stock": 20, "score": 0.85,
             "reason": "x", "matched_tags": []}
        ],
        "excluded": [],
    }
    llm = _fake(json.dumps(missing_name), json.dumps(missing_name), json.dumps(missing_name))
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.status == "needs_human"
    assert r.attempts == 3
    assert "name" in r.error


def test_invalid_enum_blocked():
    bad_enum = {
        "recommendations": [
            {"product_id": "p1", "name": "降噪蓝牙耳机 Pro", "price": 399.0, "stock": 20,
             "score": 0.85, "reason": "x", "matched_tags": []}
        ],
        "excluded": [{"product_id": "p2", "name": "降噪蓝牙耳机 Lite", "exclude_reason": "wrong_reason"}],
    }
    llm = _fake(json.dumps(bad_enum), json.dumps(bad_enum), json.dumps(bad_enum))
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.status == "needs_human"
    assert "exclude_reason" in r.error


# ---------- 数据一致：price 与输入不符 ----------

def test_price_mismatch_blocks():
    bad_price = {
        "recommendations": [
            {"product_id": "p1", "name": "降噪蓝牙耳机 Pro", "price": 399.99, "stock": 20,
             "score": 0.85, "reason": "x", "matched_tags": ["蓝牙"]}
        ],
        "excluded": [{"product_id": "p2", "name": "降噪蓝牙耳机 Lite", "exclude_reason": "out_of_stock"}],
    }
    llm = _fake(json.dumps(bad_price), json.dumps(bad_price), json.dumps(bad_price))
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.status == "needs_human"
    assert "price" in r.error and "不一致" in r.error


# ---------- 重试耗尽 / LLM 硬失败 ----------

def test_retry_exhausted_needs_human():
    llm = _fake("坏输出", "还是坏", "依旧坏")
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.status == "needs_human"
    assert r.attempts == 3  # 1 次初始 + 2 次重试
    assert r.error and r.data is None


def test_llm_hard_failure_failed():
    llm = _fake(LLMError("所有 provider 均失败", retryable=False))
    r = run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    assert r.status == "failed"
    assert "LLM 调用失败" in r.error


# ---------- LLM 配置透传 ----------

def test_llm_config_passed():
    llm = _fake(json.dumps(VALID_OUTPUT))
    run_recommend(PROFILE, PRODUCTS, QUERY, llm)
    kwargs = llm.calls[0]["kwargs"]
    assert kwargs["temperature"] == 0.3
    assert kwargs["response_format"] == {"type": "json_object"}
    assert kwargs["max_tokens"] == 1500


# ---------- 与 LLMClient 集成 ----------

def test_recommend_with_llm_client():
    def responder(i, payload):
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["temperature"] == 0.3
        return {"text": json.dumps(VALID_OUTPUT), "tokens": 10, "cost": 0.001}

    client = LLMClient({"text": [MockProvider("deepseek", "text", responder)], "embedding": []})
    r = recommend_with_client(PROFILE, PRODUCTS, QUERY, client)
    assert r.ok


# ---------- extract_json 兜底 ----------

def test_extract_json_markdown_fence():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_extract_json_embedded_object():
    assert extract_json('前缀文字 {"recommendations": [], "excluded": []} 后缀') == {
        "recommendations": [], "excluded": []
    }


def test_extract_json_invalid_raises():
    with pytest.raises(ValueError):
        extract_json("完全没有JSON")
