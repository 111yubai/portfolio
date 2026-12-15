"""MCP 工具：外部客服机器人/第三方接入（stdio）。"""
from .registry import approval_list, approval_required, dispatch, get, register
from .search_product import CATEGORY_ENUM, SEARCH_PRODUCT_SCHEMA, search_product

__all__ = [
    "CATEGORY_ENUM",
    "SEARCH_PRODUCT_SCHEMA",
    "approval_list",
    "approval_required",
    "dispatch",
    "get",
    "register",
    "search_product",
]
