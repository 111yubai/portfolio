"""L1 单元层：裁判函数（exact/contains/regex/json_schema/semantic/llm_judge/metrics）单独测试。"""
from __future__ import annotations

from tests.evals.eval_utils import (
    compute_metrics,
    contains_check,
    exact_match,
    json_schema_check,
    llm_judge,
    regex_check,
    semantic_similarity,
)


def test_exact_match():
    assert exact_match("a", "a") is True
    assert exact_match(" a ", "a") is True
    assert exact_match("a", "b") is False


def test_contains_check():
    assert contains_check("hello world", "world") is True
    assert contains_check("hello", "xyz") is False


def test_regex_check():
    assert regex_check("abc123", r"\d+") is True
    assert regex_check("abc", r"\d+") is False


def test_json_schema_check():
    schema = {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}}}
    assert json_schema_check({"a": 1}, schema) is True
    assert json_schema_check({}, schema) is False      # 缺必填
    assert json_schema_check({"a": "x"}, schema) is False  # 类型错


def test_semantic_similarity():
    assert semantic_similarity("abc", "abc") == 1.0
    assert semantic_similarity("abc", "xyz") < 1.0


def test_llm_judge():
    r = llm_judge("无过敏原 有推荐理由 有库存信息", ["无过敏原", "有推荐理由", "有库存信息"])
    assert r["passed"] is True
    assert r["score"] == 1.0


def test_llm_judge_injectable():
    def judge(actual, rubric):
        return {"passed": True, "score": 1.0, "reason": "mock"}
    r = llm_judge("x", ["a"], judge_fn=judge)
    assert r["passed"] is True and r["reason"] == "mock"


def test_compute_metrics():
    m = compute_metrics([{"passed": True}, {"passed": True}, {"passed": False}])
    assert m["total"] == 3 and m["passed"] == 2 and m["failed"] == 1
    assert m["pass_rate"] == round(2 / 3, 4)
