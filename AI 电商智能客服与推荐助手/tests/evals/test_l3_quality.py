"""L3 质量层：semantic_similarity + llm_judge。"""
from __future__ import annotations

from tests.evals.eval_utils import llm_judge, semantic_similarity
from tests.evals.golden import GOLDEN
from tests.evals.runner import run_case, run_evals


def _case(cid):
    return next(c for c in GOLDEN if c["id"] == cid)


def test_semantic_similarity_self():
    assert semantic_similarity("无过敏原 有库存", "无过敏原 有库存") == 1.0


def test_llm_judge_with_judge_fn():
    def judge(actual, rubric):
        return {"passed": True, "score": 1.0, "reason": "LLM 判定通过"}

    r = llm_judge("任意", ["r1"], judge_fn=judge)
    assert r["passed"] is True and r["reason"] == "LLM 判定通过"


def test_g002_no_allergen(target):
    r = run_case(_case("g002"), target)
    assert r["tier"] == "l3"
    assert r["passed"] is True


def test_g005_no_price_fabrication(target):
    r = run_case(_case("g005"), target)
    assert r["passed"] is True


def test_l3_pass_rate_above_threshold(target):
    res = run_evals(GOLDEN, target, tier="l3")
    assert res["metrics"]["l3"]["pass_rate"] >= 0.70
