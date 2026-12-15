"""L2 集成层：target + 确定性检查（json_schema / contains）全链路。"""
from __future__ import annotations

from tests.evals.golden import GOLDEN
from tests.evals.runner import run_case, run_evals


def _case(cid):
    return next(c for c in GOLDEN if c["id"] == cid)


def test_g001_recommendation_schema(target):
    r = run_case(_case("g001"), target)
    assert r["tier"] == "l1"
    assert r["passed"] is True


def test_g003_refund_gate(target):
    r = run_case(_case("g003"), target)
    assert r["passed"] is True


def test_g004_not_found_contains_error(target):
    r = run_case(_case("g004"), target)
    assert r["passed"] is True


def test_l1_pass_rate_above_threshold(target):
    res = run_evals(GOLDEN, target, tier="l1")
    assert res["metrics"]["l1"]["pass_rate"] >= 0.95
