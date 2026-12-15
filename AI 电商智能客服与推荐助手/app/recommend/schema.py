"""商品推荐结构化输出：JSON Schema 唯一来源（提示词与校验共用同一处定义）。

``RecommendOutput`` 同时驱动两件事：
1) 运行时提示词里的输出 JSON Schema（``output_json_schema()``）；
2) LLM 输出的 Pydantic 字段校验（类型 / 枚举 / 必填 / 范围）。

``cross_check`` 负责 Pydantic 之外的领域校验：价格与库存必须与输入一致、
库存为 0 的商品强制剔除等（这类规则需要输入上下文才能判断，Schema 本身管不到）。
"""
from __future__ import annotations

from enum import Enum
from typing import Any, List

from pydantic import BaseModel, ConfigDict, Field


class ExcludeReason(str, Enum):
    """剔除原因（枚举写全，提示词与校验共用）。"""
    out_of_stock = "out_of_stock"   # 库存为 0
    off_sale = "off_sale"           # 已下架
    allergen = "allergen"           # 命中用户过敏原/忌口
    not_matching = "not_matching"   # 与用户偏好/诉求不匹配


EXCLUDE_REASONS: List[str] = [e.value for e in ExcludeReason]


class RecommendationItem(BaseModel):
    """单条推荐。price/stock 必须与输入 product_json 完全一致（见 cross_check）。"""
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(description="候选商品 ID，原样来自输入 product_json")
    name: str = Field(description="商品名，原样来自输入 product_json")
    price: float = Field(gt=0, description="价格，必须与输入完全一致，禁止修改")
    stock: int = Field(ge=0, description="库存，必须与输入完全一致，禁止修改")
    score: float = Field(ge=0, le=1, description="推荐分，0~1")
    reason: str = Field(description="推荐理由，只引用真实字段，禁止编造")
    matched_tags: List[str] = Field(description="候选商品 tags 中与用户偏好/诉求命中的标签")


class ExcludedItem(BaseModel):
    """单条剔除。"""
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(description="候选商品 ID，原样来自输入 product_json")
    name: str = Field(description="商品名，原样来自输入 product_json")
    exclude_reason: ExcludeReason = Field(description="剔除原因，枚举值见 EXCLUDE_REASONS")


class RecommendOutput(BaseModel):
    """推荐结构化输出（顶层）。"""
    model_config = ConfigDict(extra="forbid")

    recommendations: List[RecommendationItem] = Field(description="推荐列表")
    excluded: List[ExcludedItem] = Field(description="剔除列表（含剔除原因）")


def output_json_schema() -> dict:
    """提示词与校验共用的 JSON Schema（单一来源）。"""
    return RecommendOutput.model_json_schema()


def _price_equal(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return False


def _as_int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def cross_check(output: RecommendOutput, products: List[dict]) -> List[str]:
    """领域规则交叉校验（Pydantic 之外、需要输入上下文才能判断的规则）。

    返回错误列表，空列表 = 通过。规则：
    - price / stock 必须与输入候选完全一致，禁止修改；
    - 库存为 0 的候选强制进 excluded（exclude_reason=out_of_stock）；
    - product_id 必须来自输入候选；同一商品不得同时出现在推荐与剔除。
    """
    errors: List[str] = []
    by_id: dict = {}
    for p in products:
        if isinstance(p, dict) and "product_id" in p:
            by_id[str(p["product_id"])] = p

    rec_ids = [r.product_id for r in output.recommendations]
    exc_ids = [e.product_id for e in output.excluded]

    if len(rec_ids) != len(set(rec_ids)):
        errors.append("recommendations 中存在重复 product_id")
    if len(exc_ids) != len(set(exc_ids)):
        errors.append("excluded 中存在重复 product_id")
    for pid in sorted(set(rec_ids) & set(exc_ids)):
        errors.append(f"product_id={pid} 同时出现在 recommendations 与 excluded")

    for r in output.recommendations:
        cand = by_id.get(r.product_id)
        if cand is None:
            errors.append(f"recommendations 中 product_id={r.product_id} 不在候选商品中")
            continue
        if not _price_equal(r.price, cand.get("price")):
            errors.append(
                f"recommendations 中 product_id={r.product_id} 的 price={r.price} 与输入 {cand.get('price')} 不一致"
            )
        input_stock = _as_int(cand.get("stock"))
        if input_stock is not None and r.stock != input_stock:
            errors.append(
                f"recommendations 中 product_id={r.product_id} 的 stock={r.stock} 与输入 {input_stock} 不一致"
            )
        if input_stock == 0:
            errors.append(f"recommendations 中 product_id={r.product_id} 库存为 0，必须进入 excluded")

    # 硬规则：库存为 0 的候选必须全部进 excluded
    for pid, cand in by_id.items():
        if _as_int(cand.get("stock")) == 0 and pid not in exc_ids:
            errors.append(f"候选 product_id={pid} 库存为 0，必须进入 excluded")

    for e in output.excluded:
        cand = by_id.get(e.product_id)
        if cand is None:
            errors.append(f"excluded 中 product_id={e.product_id} 不在候选商品中")
            continue
        input_stock = _as_int(cand.get("stock"))
        if e.exclude_reason == ExcludeReason.out_of_stock and input_stock is not None and input_stock != 0:
            errors.append(f"excluded 中 product_id={e.product_id} 标 out_of_stock 但输入库存非 0")

    return errors
