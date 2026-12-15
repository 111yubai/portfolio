"""MCP server（stdio 传输）：把工具暴露给外部客服机器人/第三方。

启动：``python -m app.mcp.server``
"""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .search_product import SEARCH_PRODUCT_SCHEMA, Category, search_product as _search

mcp = MCPServer("ecommerce-assistant")


@mcp.tool(
    name=SEARCH_PRODUCT_SCHEMA["name"],
    description=SEARCH_PRODUCT_SCHEMA["description"],
)
def search_product(keyword: str, category: Category = "") -> dict:
    """商品搜索（只读）：按关键词/分类搜索在售商品。"""
    return _search(keyword, category)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
