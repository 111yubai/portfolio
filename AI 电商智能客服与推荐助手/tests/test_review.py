"""规则审核/校验引擎测试：通过 / 阻断 / 警告 / 空输入 / 可插拔 / 异常 / 冲突。"""
from __future__ import annotations

from app.review import (
    ReviewEngine,
    rule_allergen,
    rule_compliance,
    rule_price,
    rule_stock,
)

VALID_RESULT = {
    "recommendations": [
        {"product_id": "p1", "name": "蓝牙耳机", "price": 199.0, "stock": 10,
         "score": 0.9, "reason": "命中偏好", "matched_tags": ["蓝牙"]}
    ],
    "excluded": [],
}

CTX = {"catalog": {"p1": {"price": 199.0}}, "allergies": ["花生"], "forbidden_tags": ["违禁"]}


# ---------- 通过：合法推荐 → passed ----------

def test_pass_valid_recommendation():
    engine = ReviewEngine()
    r = engine.review(VALID_RESULT, CTX)
    assert r["verdict"] == "passed"
    assert r["total_score"] == 100.0
    assert len(r["dimensions"]) == 4


# ---------- 阻断：库存=0 → blocked ----------

def test_block_stock_zero():
    engine = ReviewEngine()
    result = {"recommendations": [
        {"product_id": "p2", "price": 10.0, "stock": 0, "matched_tags": []}
    ]}
    r = engine.review(result, CTX)
    assert r["verdict"] == "blocked"


def test_block_allergen():
    engine = ReviewEngine()
    result = {"recommendations": [
        {"product_id": "p2", "price": 10.0, "stock": 5, "matched_tags": ["花生"]}
    ]}
    r = engine.review(result, {"allergies": ["花生"]})
    assert r["verdict"] == "blocked"


# ---------- 警告：价格待核 → warning ----------

def test_warning_price_mismatch():
    engine = ReviewEngine()
    result = {"recommendations": [
        {"product_id": "p1", "price": 299.0, "stock": 10, "matched_tags": ["蓝牙"]}
    ]}
    r = engine.review(result, CTX)  # 目录价 199.0
    assert r["verdict"] == "warning"
    assert any(d["dimension"] == "price" and d["verdict"] == "warning" for d in r["dimensions"])


# ---------- 空输入 → blocked ----------

def test_empty_input_blocked():
    engine = ReviewEngine()
    for empty in ({}, None, {"recommendations": []}):
        r = engine.review(empty, CTX)
        assert r["verdict"] == "blocked"
        assert r["total_score"] == 0.0


# ---------- 每维独立可测 ----------

def test_rule_stock_independent():
    assert rule_stock(VALID_RESULT, CTX)["verdict"] == "passed"
    assert rule_stock({"recommendations": [{"stock": 0}]}, CTX)["verdict"] == "blocked"


def test_rule_price_independent():
    assert rule_price(VALID_RESULT, CTX)["verdict"] == "passed"
    assert rule_price(VALID_RESULT, {})["verdict"] == "warning"  # 缺目录无法判定


def test_rule_allergen_independent():
    assert rule_allergen(VALID_RESULT, {"allergies": ["花生"]})["verdict"] == "passed"
    assert rule_allergen({"recommendations": [{"matched_tags": ["花生"]}]},
                         {"allergies": ["花生"]})["verdict"] == "blocked"
    assert rule_allergen(VALID_RESULT, {})["verdict"] == "passed"  # 无忌口跳过


def test_rule_compliance_independent():
    assert rule_compliance(VALID_RESULT, {"forbidden_tags": ["违禁"]})["verdict"] == "passed"
    assert rule_compliance({"recommendations": [{"matched_tags": ["违禁"]}]},
                           {"forbidden_tags": ["违禁"]})["verdict"] == "blocked"


# ---------- 规则可插拔 / 异常 / 冲突取最严 ----------

def test_rule_pluggable():
    def custom_rule(result, ctx):
        return {"verdict": "passed", "score": 100, "reason": "custom"}

    engine = ReviewEngine(rules=[("stock", 0.5, rule_stock), ("custom", 0.5, custom_rule)])
    r = engine.review(VALID_RESULT, CTX)
    assert r["verdict"] == "passed"
    assert any(d["dimension"] == "custom" for d in r["dimensions"])


def test_rule_exception_marks_warning():
    def boom(result, ctx):
        raise RuntimeError("boom")

    engine = ReviewEngine(rules=[("boom", 1.0, boom)])
    r = engine.review(VALID_RESULT, CTX)
    assert r["verdict"] == "warning"
    assert "规则异常" in r["dimensions"][0]["reason"]


def test_rule_conflict_strictest():
    # stock 阻断 + price 通过 → 整体 blocked（取最严）
    result = {"recommendations": [{"product_id": "p2", "price": 10.0, "stock": 0, "matched_tags": []}]}
    engine = ReviewEngine()
    r = engine.review(result, CTX)
    assert r["verdict"] == "blocked"
