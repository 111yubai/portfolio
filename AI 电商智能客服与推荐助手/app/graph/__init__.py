"""知识图谱模块：关系表存储，用于推荐 + 关联销售。

节点类型：product / category / attribute
关系类型：belongs_to（商品→类目）/ related（相关）/ substitute（替代）
"""
from .store import GraphStore

__all__ = ["GraphStore"]
