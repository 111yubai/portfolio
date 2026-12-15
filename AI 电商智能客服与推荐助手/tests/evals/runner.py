"""Evals 运行器：run_case / run_evals，自动分层 L1(确定性)/L3(质量)。"""
from __future__ import annotations

from . import eval_utils

# L1/L2 确定性检查；L3 质量检查
L1_CHECKS = {"exact", "contains", "regex", "json_schema"}
L3_CHECKS = {"semantic", "llm_judge"}


def tier_of(check: str) -> str:
    """check 类型 → 分层（l1 确定性 / l3 质量）。l2 集成层复用 l1 的确定性检查。"""
    return "l1" if check in L1_CHECKS else "l3"


def apply_check(case: dict, output) -> dict:
    check = case["check"]
    if check == "exact":
        return {"passed": eval_utils.exact_match(output, case.get("expected_value"))}
    if check == "contains":
        return {"passed": eval_utils.contains_check(eval_utils.to_json(output), case["needle"])}
    if check == "regex":
        return {"passed": eval_utils.regex_check(output, case.get("pattern"))}
    if check == "json_schema":
        return {"passed": eval_utils.json_schema_check(output, case["schema"])}
    if check == "semantic":
        score = eval_utils.semantic_similarity(output, case.get("expected_value"))
        return {"passed": score >= case.get("threshold", 0.5), "score": round(score, 4)}
    if check == "llm_judge":
        return eval_utils.llm_judge(eval_utils.to_json(output), case.get("rubric"))
    return {"passed": False, "reason": f"未知 check: {check}"}


def run_case(case: dict, target) -> dict:
    output = target(case["input"])
    result = apply_check(case, output)
    result.update({"id": case["id"], "check": case["check"], "tier": tier_of(case["check"]), "output": output})
    return result


def run_evals(cases, target, tier: str = "all") -> dict:
    """运行评测，按分层分组计算指标。tier: l1/l2/l3/all。"""
    results = [run_case(c, target) for c in cases]

    if tier in ("l1", "l2"):
        results = [r for r in results if r["tier"] == "l1"]
    elif tier == "l3":
        results = [r for r in results if r["tier"] == "l3"]

    by_tier: dict = {}
    for r in results:
        by_tier.setdefault(r["tier"], []).append(r)

    metrics = {t: eval_utils.compute_metrics(rs) for t, rs in by_tier.items()}
    return {"results": results, "metrics": metrics}
