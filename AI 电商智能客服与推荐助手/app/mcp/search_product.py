"""search_product MCP 工具：商品搜索（只读）。

schema 先定义（name / description / inputSchema 标全必填/枚举/默认值），再注册。
"""
from __future__ import annotations

from typing import Literal

from .registry import register

CATEGORY_ENUM = ["", "数码", "服饰", "食品", "家居", "美妆"]

# 供 SDK 装饰器生成带枚举的 inputSchema（与 SEARCH_PRODUCT_SCHEMA 保持一致）
Category = Literal[tuple(CATEGORY_ENUM)]

SEARCH_PRODUCT_SCHEMA = {
    "name": "search_product",
    "description": (
        "按关键词/分类搜索在售商品。"
        "何时该用：用户想按关键词或分类查找商品（如「搜蓝牙耳机」「数码分类下有什么」）。"
        "何时不该用：不推荐个性化商品（用 recommend_product）、不查订单/售后、不新建或修改商品。"
    ),
    "destructive_level": "read_only",
    "inputSchema": {
        "type": "object",
        "properties": {
            "keyword": {
                "type": "string",
                "minLength": 1,
                "description": "搜索关键词（必填）",
            },
            "category": {
                "type": "string",
                "enum": CATEGORY_ENUM,
                "default": "",
                "description": "商品分类（可选，空串=不限分类）",
            },
        },
        "required": ["keyword"],
    },
}

_TBD = ("待定", "TBD", "TODO", "todo")


def _contains_tbd(text: str) -> bool:
    return any(w in (text or "") for w in _TBD)


def _default_search(keyword: str, category: str) -> list:
    """生产实现：调后端 GET /products。"""
    import requests

    resp = requests.get(
        "http://localhost:8000/products",
        params={"keyword": keyword, "category": category},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json().get("data", {}).get("items", [])


def search_product(keyword=None, category="", search_fn=None):
    """搜索商品，返回商品列表 JSON；失败返回 {"error": 具体原因}，不裸抛。"""
    keyword = (keyword or "").strip()
    category = category or ""

    # 「待定」占位 → 拦截（必填）/ 补全默认（可选）
    if not keyword or _contains_tbd(keyword):
        return {"error": "参数 keyword 缺失或非法（不能为空或「待定」）"}
    if _contains_tbd(category):
        category = ""  # 可选参数为「待定」→ 补全默认
    if category not in CATEGORY_ENUM:
        return {"error": f"参数 category 非法：{category!r}，仅支持 {CATEGORY_ENUM}"}

    try:
        products = (search_fn or _default_search)(keyword, category)
    except Exception as e:  # 依赖不可用 → 不裸抛
        return {"error": f"商品搜索服务不可用：{e}"}

    if not isinstance(products, list):
        products = []
    return {"products": products}


register(SEARCH_PRODUCT_SCHEMA, search_product, destructive_level="read_only")
