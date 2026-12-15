"""知识图谱测试：查询 / 相关 / 校验（环）/ 空图 / 幂等 / 孤立节点。"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.enums import NodeType, RelationType
from app.graph import GraphStore
from app.models import Base, GraphEdge, GraphNode


@pytest.fixture
def graph_store(tmp_path):
    db_path = tmp_path / "graph.db"
    eng = create_engine(f"sqlite:///{db_path}", future=True)

    @event.listens_for(eng, "connect")
    def _fk(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(eng)
    factory = sessionmaker(bind=eng, expire_on_commit=False)
    yield GraphStore(factory)
    eng.dispose()


def _seed(graph_store):
    graph_store.upsert_node("product:P1001", NodeType.product, "蓝牙耳机", external_id="P1001")
    graph_store.upsert_node("product:P1002", NodeType.product, "无线耳机", external_id="P1002")
    graph_store.upsert_node("product:P1003", NodeType.product, "降噪耳机", external_id="P1003")
    graph_store.upsert_node("category:electronics", NodeType.category, "数码家电")
    graph_store.upsert_node("attribute:bluetooth", NodeType.attribute, "蓝牙")
    graph_store.add_edge("product:P1001", "category:electronics", RelationType.belongs_to)
    graph_store.add_edge("product:P1001", "product:P1002", RelationType.related)
    graph_store.add_edge("product:P1001", "product:P1003", RelationType.substitute)


def test_query_node_returns_node_and_relations(graph_store):
    _seed(graph_store)
    r = graph_store.get_node_with_relations("product:P1001")
    assert r.ok
    data = r.data
    assert data["node"]["node_key"] == "product:P1001"
    assert data["node"]["node_type"] == "product"
    assert [n["node_key"] for n in data["relations"]["belongs_to"]] == ["category:electronics"]
    assert [n["node_key"] for n in data["relations"]["related"]] == ["product:P1002"]
    assert [n["node_key"] for n in data["relations"]["substitute"]] == ["product:P1003"]


def test_get_related_both_directions(graph_store):
    _seed(graph_store)
    r1 = graph_store.get_related("product:P1001")
    assert r1.ok and [n["node_key"] for n in r1.data] == ["product:P1002"]
    # 无向：反向也能查到
    r2 = graph_store.get_related("product:P1002")
    assert r2.ok and [n["node_key"] for n in r2.data] == ["product:P1001"]


def test_get_category(graph_store):
    _seed(graph_store)
    r = graph_store.get_category("product:P1001")
    assert r.ok and [n["node_key"] for n in r.data] == ["category:electronics"]


def test_cycle_validation_reports_error(graph_store):
    graph_store.upsert_node("a", NodeType.product, "A")
    graph_store.upsert_node("b", NodeType.product, "B")
    graph_store.upsert_node("c", NodeType.product, "C")
    graph_store.add_edge("a", "b", RelationType.related)
    graph_store.add_edge("b", "c", RelationType.related)
    graph_store.add_edge("c", "a", RelationType.related)  # 形成环 a→b→c→a

    r = graph_store.validate()
    assert r.ok is False
    assert len(r.data["cycles"]) >= 1
    assert r.data["has_errors"] is True


def test_empty_graph_returns_empty(graph_store):
    r = graph_store.validate()
    assert r.ok is True
    assert r.data["node_count"] == 0
    assert r.data["edge_count"] == 0
    assert graph_store.get_node(node_key="nonexistent").data is None
    assert graph_store.get_related("nonexistent").data == []


def test_idempotent_incremental_update(graph_store):
    r1 = graph_store.upsert_node("product:P1001", NodeType.product, "蓝牙耳机")
    r2 = graph_store.upsert_node("product:P1001", NodeType.product, "蓝牙耳机")
    assert r1.data["created"] is True
    assert r2.data["created"] is False  # 幂等

    graph_store.upsert_node("product:P1002", NodeType.product, "无线耳机")
    e1 = graph_store.add_edge("product:P1001", "product:P1002", RelationType.related)
    e2 = graph_store.add_edge("product:P1001", "product:P1002", RelationType.related)
    assert e1.data["created"] is True
    assert e2.data["created"] is False  # 幂等

    # 无重复
    with graph_store.session_factory() as s:
        assert s.execute(select(func.count()).select_from(GraphNode)).scalar_one() == 2
        assert s.execute(select(func.count()).select_from(GraphEdge)).scalar_one() == 1


def test_isolated_node_detected(graph_store):
    graph_store.upsert_node("product:P1001", NodeType.product, "蓝牙耳机")
    graph_store.upsert_node("product:P1002", NodeType.product, "无线耳机")
    graph_store.add_edge("product:P1001", "product:P1002", RelationType.related)

    # 加一个孤立节点
    graph_store.upsert_node("product:P9999", NodeType.product, "孤品")
    r = graph_store.validate()
    assert r.ok is True  # 孤立节点不是错误，只是警告
    assert "product:P9999" in r.data["isolated_nodes"]


def test_add_edge_missing_node(graph_store):
    r = graph_store.add_edge("product:P1001", "product:P9999", RelationType.related)
    assert r.ok is False
    assert r.error_code == "NOT_FOUND"
