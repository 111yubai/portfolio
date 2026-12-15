"""记忆管理测试：短期键值 / 长期向量 / 会话检查点 / 默认值。"""
from __future__ import annotations

import chromadb

from app.enums import UserRole
from app.memory import (
    LongTermMemory,
    MemoryStore,
    get_store,
    load_checkpoint,
    save_checkpoint,
)
from app.models import User
from app.rag import ChromaStore, DeterministicEmbedding


def _seed_user(session) -> int:
    u = User(username="alice", password_hash="x", role=UserRole.customer)
    session.add(u)
    session.commit()
    return u.id


# ---------- 短期记忆：存取往返一致 / 默认值 ----------

def test_short_term_roundtrip(session):
    store = MemoryStore()
    uid = _seed_user(session)
    store.put(session, ("user", uid, "preference"), "theme", {"color": "dark"})
    assert store.get(session, ("user", uid, "preference"), "theme") == {"color": "dark"}


def test_short_term_upsert_overwrite(session):
    store = MemoryStore()
    uid = _seed_user(session)
    store.put(session, ("user", uid, "fact"), "city", "北京")
    store.put(session, ("user", uid, "fact"), "city", "上海")  # 覆盖
    assert store.get(session, ("user", uid, "fact"), "city") == "上海"


def test_short_term_default(session):
    store = MemoryStore()
    uid = _seed_user(session)
    assert store.get(session, ("user", uid, "preference"), "missing", default="DEF") == "DEF"
    assert store.get(session, ("user", uid, "preference"), "missing") is None  # 无记录 → 默认 None，不报错


def test_short_term_recent(session):
    store = MemoryStore()
    uid = _seed_user(session)
    for i in range(5):
        store.put(session, ("user", uid, "fact"), f"k{i}", i)
    assert store.recent(session, ("user", uid, "fact"), n=3) == [4, 3, 2]  # 最近 3 条（id 倒序）


def test_get_preference(session):
    store = MemoryStore()
    uid = _seed_user(session)
    store.put(session, ("user", uid, "preference"), "allergy", ["花生"])
    assert store.get_preference(session, uid, "allergy") == ["花生"]
    assert store.get_preference(session, uid, "missing", default=[]) == []


def test_get_store_singleton():
    assert get_store() is get_store()


# ---------- 长期记忆：存 + 搜命中 ----------

def test_long_term_store_search():
    lt = LongTermMemory(
        store=ChromaStore(collection_name="memory", client=chromadb.Client()),
        embedder=DeterministicEmbedding(256),
    )
    lt.store_long_term("蓝牙耳机降噪", metadata={"type": "product"})
    lt.store_long_term("坚果零食", metadata={"type": "product"})
    hits = lt.search_long_term("蓝牙耳机", top_k=5)
    assert hits, "应命中"
    assert hits[0]["text"] == "蓝牙耳机降噪"
    assert hits[0]["metadata"]["type"] == "product"


def test_long_term_empty_search_returns_empty():
    lt = LongTermMemory(
        store=ChromaStore(collection_name="memory_empty", client=chromadb.Client()),
        embedder=DeterministicEmbedding(256),
    )
    assert lt.search_long_term("任意") == []


# ---------- 会话检查点：断点续聊 ----------

def test_checkpoint_roundtrip(session):
    uid = _seed_user(session)
    msgs = [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "你好！有什么可以帮你？"},
    ]
    save_checkpoint(session, "sess1", uid, msgs)
    assert load_checkpoint(session, "sess1") == msgs


def test_checkpoint_resume_overwrite(session):
    uid = _seed_user(session)
    save_checkpoint(session, "sess1", uid, [{"role": "user", "content": "第一轮"}])
    save_checkpoint(session, "sess1", uid, [{"role": "user", "content": "第二轮"}])  # 覆盖
    loaded = load_checkpoint(session, "sess1")
    assert loaded == [{"role": "user", "content": "第二轮"}]


def test_checkpoint_missing_returns_empty(session):
    assert load_checkpoint(session, "nonexistent") == []
