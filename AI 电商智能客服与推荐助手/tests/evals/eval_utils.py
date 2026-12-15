"""Evals 裁判函数：exact / contains / regex / json_schema / semantic / llm_judge / compute_metrics。"""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher


def exact_match(actual, expected) -> bool:
    """精确匹配（去首尾空白）。"""
    return str(actual).strip() == str(expected).strip()


def contains_check(actual, needle) -> bool:
    """包含检查：needle 是 actual 的子串。"""
    return str(needle) in str(actual)


def regex_check(actual, pattern) -> bool:
    """正则匹配。"""
    return re.search(pattern, str(actual)) is not None


def json_schema_check(actual, schema) -> bool:
    """JSON Schema 校验；缺 jsonschema 时回退为 required 键校验。"""
    try:
        import jsonschema

        jsonschema.validate(actual, schema)
        return True
    except ImportError:
        return _minimal_schema_check(actual, schema)
    except Exception:
        return False


def _minimal_schema_check(actual, schema) -> bool:
    if not isinstance(schema, dict) or not isinstance(actual, dict):
        return False
    return all(k in actual for k in schema.get("required", []))


def semantic_similarity(a, b) -> float:
    """字符串相似度（difflib SequenceMatcher，0~1）。"""
    return SequenceMatcher(None, str(a), str(b)).ratio()


def llm_judge(actual, rubric, judge_fn=None) -> dict:
    """LLM 裁判。judge_fn(actual, rubric) -> {passed, score, reason}；缺省走确定性关键词兜底。"""
    if judge_fn is not None:
        return judge_fn(actual, rubric)
    rubric = rubric or []
    hits = sum(1 for r in rubric if str(r) in str(actual))
    score = (hits / len(rubric)) if rubric else 1.0
    return {"passed": score >= 0.5, "score": round(score, 4), "reason": f"命中 {hits}/{len(rubric)} 条 rubric"}


def compute_metrics(results) -> dict:
    """results: list of {passed, ...}。返回 {total, passed, failed, pass_rate}。"""
    total = len(results)
    passed = sum(1 for r in results if r.get("passed"))
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
    }


def to_json(obj) -> str:
    """对象 → JSON 字符串（供 contains/llm_judge 使用）。"""
    return json.dumps(obj, ensure_ascii=False)
