"""知识图谱存储 + 关系查询 + 图校验。

- 节点/边结构化存储，支持按 id 或 node_key 查询
- 关系查询：所属类目（belongs_to 出向）、相关商品/替代商品（双向）
- 增量更新幂等：节点按 node_key upsert，边按 (source,target,relation) 去重
- 校验：孤立节点（警告）、环（错误）、缺失引用（错误）
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..enums import NodeType, RelationType
from ..models import GraphEdge, GraphNode
from ..result import ALREADY_EXISTS, INTERNAL_ERROR, NOT_FOUND, VALIDATION_ERROR, Result


def _node_dict(n: GraphNode) -> dict:
    return {
        "id": n.id,
        "node_key": n.node_key,
        "node_type": n.node_type.value,
        "label": n.label,
        "external_id": n.external_id,
        "properties": n.properties,
    }


def _coerce(enum_cls, value):
    if isinstance(value, enum_cls):
        return value
    try:
        return enum_cls(value)
    except (ValueError, TypeError):
        return None


class GraphStore:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    # ---------- 节点 ----------

    def upsert_node(
        self,
        node_key: str,
        node_type,
        label: str,
        external_id: Optional[str] = None,
        properties: Optional[Any] = None,
    ) -> Result:
        """幂等写入/更新节点：按 node_key 存在则更新，否则插入。"""
        node_type = _coerce(NodeType, node_type)
        if node_type is None:
            return Result.failure(VALIDATION_ERROR, f"非法节点类型：{node_type!r}")
        session = self.session_factory()
        try:
            node = session.execute(
                select(GraphNode).where(GraphNode.node_key == node_key)
            ).scalar_one_or_none()
            if node is not None:
                node.label = label
                if external_id is not None:
                    node.external_id = external_id
                if properties is not None:
                    node.properties = properties
                session.commit()
                return Result.success({"node": _node_dict(node), "created": False})
            node = GraphNode(
                node_key=node_key, node_type=node_type, label=label,
                external_id=external_id, properties=properties,
            )
            session.add(node)
            session.commit()
            session.refresh(node)
            return Result.success({"node": _node_dict(node), "created": True})
        except IntegrityError as e:
            session.rollback()
            return Result.failure(ALREADY_EXISTS, f"节点已存在：{node_key}")
        except Exception as e:
            session.rollback()
            return Result.failure(INTERNAL_ERROR, f"写入节点失败：{e}")
        finally:
            session.close()

    def get_node(self, node_key: Optional[str] = None, node_id: Optional[int] = None) -> Result:
        """按 node_key 或 id 查询节点；不存在返回 None（不报错）。"""
        if node_id is None and node_key is None:
            return Result.failure(VALIDATION_ERROR, "需提供 node_key 或 node_id")
        session = self.session_factory()
        try:
            if node_id is not None:
                node = session.get(GraphNode, node_id)
            else:
                node = session.execute(
                    select(GraphNode).where(GraphNode.node_key == node_key)
                ).scalar_one_or_none()
            return Result.success(_node_dict(node) if node else None)
        finally:
            session.close()

    def list_nodes(self, node_type=None) -> Result:
        session = self.session_factory()
        try:
            stmt = select(GraphNode)
            if node_type is not None:
                stmt = stmt.where(GraphNode.node_type == _coerce(NodeType, node_type))
            nodes = session.execute(stmt.order_by(GraphNode.id)).scalars().all()
            return Result.success([_node_dict(n) for n in nodes])
        finally:
            session.close()

    # ---------- 边 ----------

    def add_edge(
        self,
        source_key: str,
        target_key: str,
        relation_type,
        properties: Optional[Any] = None,
    ) -> Result:
        """幂等新增边：同 (source,target,relation) 已存在则返回已有边，不重复插入。"""
        relation_type = _coerce(RelationType, relation_type)
        if relation_type is None:
            return Result.failure(VALIDATION_ERROR, f"非法关系类型：{relation_type!r}")
        session = self.session_factory()
        try:
            src = session.execute(
                select(GraphNode).where(GraphNode.node_key == source_key)
            ).scalar_one_or_none()
            tgt = session.execute(
                select(GraphNode).where(GraphNode.node_key == target_key)
            ).scalar_one_or_none()
            if src is None or tgt is None:
                return Result.failure(
                    NOT_FOUND, f"节点不存在：source={source_key} target={target_key}"
                )
            existing = session.execute(
                select(GraphEdge).where(
                    GraphEdge.source_id == src.id,
                    GraphEdge.target_id == tgt.id,
                    GraphEdge.relation_type == relation_type,
                )
            ).scalar_one_or_none()
            if existing is not None:
                if properties is not None:
                    existing.properties = properties
                session.commit()
                return Result.success({"edge_id": existing.id, "created": False})
            edge = GraphEdge(
                source_id=src.id, target_id=tgt.id,
                relation_type=relation_type, properties=properties,
            )
            session.add(edge)
            session.commit()
            session.refresh(edge)
            return Result.success({"edge_id": edge.id, "created": True})
        except IntegrityError as e:
            session.rollback()
            return Result.failure(ALREADY_EXISTS, f"边已存在：{source_key}->{target_key}")
        except Exception as e:
            session.rollback()
            return Result.failure(INTERNAL_ERROR, f"写入边失败：{e}")
        finally:
            session.close()

    # ---------- 关系查询 ----------

    def get_category(self, node_key: str) -> Result:
        """所属类目：belongs_to 出向邻居。"""
        return self._neighbors(node_key, RelationType.belongs_to, direction="out")

    def get_related(self, node_key: str) -> Result:
        """相关商品：related 双向邻居。"""
        return self._neighbors(node_key, RelationType.related, direction="both")

    def get_substitutes(self, node_key: str) -> Result:
        """替代商品：substitute 双向邻居。"""
        return self._neighbors(node_key, RelationType.substitute, direction="both")

    def _neighbors(self, node_key: str, relation_type: RelationType, direction: str) -> Result:
        session = self.session_factory()
        try:
            node = session.execute(
                select(GraphNode).where(GraphNode.node_key == node_key)
            ).scalar_one_or_none()
            if node is None:
                return Result.success([])  # 不存在 → 空
            neighbors: List[dict] = []
            if direction in ("out", "both"):
                for e in session.execute(
                    select(GraphEdge).where(
                        GraphEdge.source_id == node.id,
                        GraphEdge.relation_type == relation_type,
                    )
                ).scalars():
                    neighbors.append(_node_dict(e.target_node))
            if direction in ("in", "both"):
                for e in session.execute(
                    select(GraphEdge).where(
                        GraphEdge.target_id == node.id,
                        GraphEdge.relation_type == relation_type,
                    )
                ).scalars():
                    neighbors.append(_node_dict(e.source_node))
            return Result.success(neighbors)
        finally:
            session.close()

    def get_node_with_relations(self, node_key: str) -> Result:
        """返回节点 + 全部分类关系（供 Agent 工具调用的结构化结果）。"""
        session = self.session_factory()
        try:
            node = session.execute(
                select(GraphNode).where(GraphNode.node_key == node_key)
            ).scalar_one_or_none()
            if node is None:
                return Result.success(None)
            result = {
                "node": _node_dict(node),
                "relations": {
                    "belongs_to": [], "related": [], "substitute": [],
                },
            }
            for e in node.outgoing:
                if e.relation_type == RelationType.belongs_to:
                    result["relations"]["belongs_to"].append(_node_dict(e.target_node))
                elif e.relation_type == RelationType.related:
                    result["relations"]["related"].append(_node_dict(e.target_node))
                elif e.relation_type == RelationType.substitute:
                    result["relations"]["substitute"].append(_node_dict(e.target_node))
            for e in node.incoming:
                # related / substitute 为无向语义，入向也计入；belongs_to 只算出向
                if e.relation_type == RelationType.related:
                    result["relations"]["related"].append(_node_dict(e.source_node))
                elif e.relation_type == RelationType.substitute:
                    result["relations"]["substitute"].append(_node_dict(e.source_node))
            return Result.success(result)
        finally:
            session.close()

    # ---------- 校验 ----------

    def validate(self) -> Result:
        """图校验：孤立节点（警告）、环（错误）、缺失引用（错误）。"""
        session = self.session_factory()
        try:
            nodes = session.execute(select(GraphNode)).scalars().all()
            edges = session.execute(select(GraphEdge)).scalars().all()
            node_ids = {n.id for n in nodes}
            id_to_key = {n.id: n.node_key for n in nodes}

            missing_refs = [
                {"edge_id": e.id, "relation": e.relation_type.value}
                for e in edges
                if e.source_id not in node_ids or e.target_id not in node_ids
            ]
            degree: dict = defaultdict(int)
            for e in edges:
                degree[e.source_id] += 1
                degree[e.target_id] += 1
            isolated = [n.node_key for n in nodes if degree[n.id] == 0]
            cycles = self._detect_cycles(edges)
            cycles_keys = [[id_to_key.get(x, str(x)) for x in cyc] for cyc in cycles]

            report = {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "isolated_nodes": isolated,
                "missing_refs": missing_refs,
                "cycles": cycles_keys,
                "has_errors": bool(missing_refs or cycles),
            }
            if missing_refs or cycles:
                return Result.failure(
                    VALIDATION_ERROR,
                    f"图校验失败：{len(cycles)} 个环、{len(missing_refs)} 处缺失引用",
                    data=report,
                )
            return Result.success(report)
        finally:
            session.close()

    def _detect_cycles(self, edges: List[GraphEdge]) -> List[List[int]]:
        """DFS 检测有向环（含自环），返回环的节点 id 序列。"""
        adj: dict = defaultdict(list)
        for e in edges:
            adj[e.source_id].append(e.target_id)
        color: dict = {}
        cycles: List[List[int]] = []

        def dfs(u: int, path: List[int]) -> None:
            color[u] = 1
            path.append(u)
            for v in adj.get(u, []):
                if color.get(v, 0) == 1:
                    idx = path.index(v)
                    cycles.append(path[idx:] + [v])
                elif color.get(v, 0) == 0:
                    dfs(v, path)
            path.pop()
            color[u] = 2

        for u in list(adj.keys()):
            if color.get(u, 0) == 0:
                dfs(u, [])
        return cycles
