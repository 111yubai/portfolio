"""规则审核/校验引擎：对推荐结果做多维审核（库存/价格/忌口/合规）。

- 每个维度一个独立规则函数，可单独测试；
- 汇总判定：任一 blocked → 整体 blocked；warning 可带提示放行；规则冲突取最严；
- 返回结构化结果（维度评分 + 理由 + 总判定 + 加权总分）；
- 规则可插拔，新增维度不改主流程；审核失败不裸抛。
"""
from __future__ import annotations

from typing import Callable, Optional


# ---------- 单个规则函数（独立可测） ----------

def rule_stock(result: dict, ctx: dict) -> dict:
    """库存有效性：推荐的每个商品库存须 > 0。"""
    for rec in result.get("recommendations", []):
        if rec.get("stock", 0) <= 0:
            return {"verdict": "blocked", "score": 0, "reason": f"商品 {rec.get('product_id')} 库存为 0"}
    return {"verdict": "passed", "score": 100, "reason": "库存有效"}


def rule_price(result: dict, ctx: dict) -> dict:
    """价格一致性：推荐商品价格与目录一致；缺目录则无法判定 → 人工复核。"""
    catalog = ctx.get("catalog")
    if not catalog:
        return {"verdict": "warning", "score": 50, "reason": "缺目录无法判定价格，需人工复核"}
    for rec in result.get("recommendations", []):
        pid = rec.get("product_id")
        expected = catalog.get(pid, {}).get("price") if isinstance(catalog.get(pid), dict) else None
        if expected is not None and rec.get("price") != expected:
            return {"verdict": "warning", "score": 60,
                    "reason": f"商品 {pid} 价格 {rec.get('price')} 与目录 {expected} 不一致"}
    return {"verdict": "passed", "score": 100, "reason": "价格一致"}


def rule_allergen(result: dict, ctx: dict) -> dict:
    """忌口过滤：若会员有忌口，推荐商品不得含该忌口标签；无忌口则跳过。"""
    allergies = ctx.get("allergies") or []
    if not allergies:
        return {"verdict": "passed", "score": 100, "reason": "无忌口，跳过"}
    for rec in result.get("recommendations", []):
        tags = set(rec.get("tags") or []) | set(rec.get("matched_tags") or [])
        hit = [a for a in allergies if a in tags]
        if hit:
            return {"verdict": "blocked", "score": 0, "reason": f"商品 {rec.get('product_id')} 含忌口 {hit}"}
    return {"verdict": "passed", "score": 100, "reason": "无忌口冲突"}


def rule_compliance(result: dict, ctx: dict) -> dict:
    """合规性：不命中禁用标签。"""
    forbidden = ctx.get("forbidden_tags") or []
    for rec in result.get("recommendations", []):
        tags = set(rec.get("tags") or []) | set(rec.get("matched_tags") or [])
        hit = [f for f in forbidden if f in tags]
        if hit:
            return {"verdict": "blocked", "score": 0, "reason": f"商品 {rec.get('product_id')} 命中禁用标签 {hit}"}
    return {"verdict": "passed", "score": 100, "reason": "合规"}


# ---------- 汇总判定 ----------

_VERDICT_ORDER = {"passed": 0, "warning": 1, "blocked": 2}


def _stricter(a: str, b: str) -> str:
    """取更严的判定（规则冲突取最严）。"""
    return a if _VERDICT_ORDER[a] >= _VERDICT_ORDER[b] else b


DEFAULT_RULES = [
    ("stock", 0.3, rule_stock),
    ("price", 0.25, rule_price),
    ("allergen", 0.25, rule_allergen),
    ("compliance", 0.2, rule_compliance),
]


class ReviewEngine:
    """规则审核引擎：规则可插拔（list of (name, weight, fn)），汇总取最严。"""

    def __init__(self, rules: Optional[list] = None):
        self.rules = rules if rules is not None else DEFAULT_RULES

    def review(self, result, context: Optional[dict] = None) -> dict:
        context = context or {}

        # 空输入 → blocked
        if not isinstance(result, dict) or not result.get("recommendations"):
            return {"verdict": "blocked", "total_score": 0.0,
                    "reasons": ["输入为空，无法审核"], "dimensions": []}

        dimensions = []
        verdict = "passed"
        total_score = 0.0
        total_weight = 0.0
        for name, weight, rule_fn in self.rules:
            try:
                r = rule_fn(result, context)
            except Exception as e:  # 规则异常 → 该维标 warning，不崩溃
                r = {"verdict": "warning", "score": 0, "reason": f"规则异常：{e}"}
            dimensions.append({"dimension": name, "weight": weight, **r})
            verdict = _stricter(verdict, r["verdict"])
            total_score += r["score"] * weight
            total_weight += weight

        final_score = round(total_score / total_weight, 1) if total_weight else 0.0
        return {"verdict": verdict, "total_score": final_score, "dimensions": dimensions}
