"""向量检索 / RAG 模块测试：分块 / 建索引 / 检索 / 空库 / 维度重建 / 降级 / 幂等 / 聚合。"""
from __future__ import annotations

import pytest

from app.rag import (
    ChromaStore,
    DeterministicEmbedding,
    EmbeddingError,
    KeywordIndex,
    RAGIndexer,
    RAGRetriever,
    chunk_text,
)


class FailingEmbedding:
    """模拟 embedding API 超时/无 key 的失败 provider。"""
    name = "failing"
    dimension = 1024

    def embed(self, texts):
        raise EmbeddingError("embedding API 超时 / 无 key")


@pytest.fixture
def store():
    import chromadb

    return ChromaStore(collection_name="knowledge", client=chromadb.Client())


@pytest.fixture
def kw():
    return KeywordIndex()


@pytest.fixture
def emb():
    return DeterministicEmbedding(1024)


@pytest.fixture
def indexer(store, kw, emb):
    return RAGIndexer(store, emb, kw)


@pytest.fixture
def retriever(store, kw, emb):
    return RAGRetriever(store, emb, kw)


# ---------- 分块 ----------

def test_chunk_long_document():
    p = "内容" * 250  # 500 字符
    text = "\n\n".join([p] * 10)  # ~5018 字符
    chunks = chunk_text(text, chunk_size=2048)
    assert len(chunks) >= 3
    assert all(len(c) <= 2048 for c in chunks)
    assert all(c for c in chunks)


def test_chunk_preserves_content():
    paras = ["第一段", "第二段", "第三段"]
    chunks = chunk_text("\n\n".join(paras), chunk_size=2048)
    assert len(chunks) == 1
    for p in paras:
        assert p in chunks[0]


# ---------- 建索引 ----------

def test_index_document(indexer, store, kw):
    r = indexer.index_document("doc1", "标题A", "src://a", "蓝牙耳机" * 100, mode="replace")
    assert r.ok
    assert r.data["method"] == "vector"
    assert store.count() == r.data["chunks"]
    records = store.get_doc_chunks("doc1")
    idxs = [c.chunk_index for c in records]
    assert idxs == list(range(len(records)))  # chunk_index 连续
    assert all(c.doc_id == "doc1" for c in records)
    assert len(kw) == r.data["chunks"]


# ---------- 检索 ----------

def test_retrieve_topk_with_score(indexer, retriever):
    indexer.index_document("d1", "蓝牙耳机", "src1", "蓝牙耳机 降噪 音质好 续航长")
    indexer.index_document("d2", "坚果零食", "src2", "坚果零食 花生 核桃 营养")
    indexer.index_document("d3", "运动鞋", "src3", "运动鞋 跑步 透气 减震")

    r = retriever.retrieve("推荐一款降噪的蓝牙耳机", top_k=2)
    assert r.ok
    hits = r.data
    assert 0 < len(hits) <= 2
    assert all(h.score > 0 for h in hits)
    assert all(h.source for h in hits)  # 来源供引用
    assert hits[0].doc_id == "d1"


def test_empty_store_returns_empty(retriever):
    r = retriever.retrieve("任意查询")
    assert r.ok
    assert r.data == []


# ---------- 维度不匹配 ----------

def test_dimension_mismatch_rebuild(store, kw):
    emb512 = DeterministicEmbedding(512)
    idx = RAGIndexer(store, emb512, kw)
    idx.index_document("d1", "t", "s", "内容" * 100)
    assert store.dimension == 512
    assert store.count() > 0

    store.ensure_collection(1024)  # 换模型维度
    assert store.dimension == 1024
    assert store.count() == 0  # 旧数据被重建清空


# ---------- 降级 ----------

def test_degrade_on_embedding_failure(store, kw, emb):
    idx = RAGIndexer(store, emb, kw)
    idx.index_document("d1", "蓝牙耳机", "src", "蓝牙耳机 降噪 音质好")

    ret = RAGRetriever(store, FailingEmbedding(), kw)
    r = ret.retrieve("蓝牙耳机")
    assert r.ok
    assert len(r.data) >= 1
    assert all(h.method == "keyword" for h in r.data)


def test_index_degrade_to_keyword_only(store, kw):
    idx = RAGIndexer(store, FailingEmbedding(), kw)
    r = idx.index_document("d1", "t", "s", "内容" * 100)
    assert r.ok
    assert r.data["method"] == "keyword"  # 降级：仅关键词索引，不崩溃


# ---------- 幂等 ----------

def test_idempotent_reindex(indexer, store):
    indexer.index_document("d1", "t", "s", "内容" * 100, mode="replace")
    c1 = store.count()
    indexer.index_document("d1", "t", "s", "内容" * 100, mode="replace")
    assert store.count() == c1  # 不重复插入


def test_append_mode(indexer, store):
    indexer.index_document("d1", "t", "s", "内容" * 50, mode="replace")
    indexer.index_document("d1", "t", "s", "更多内容" * 50, mode="append")
    records = store.get_doc_chunks("d1")
    idxs = [c.chunk_index for c in records]
    assert idxs == sorted(idxs)
    assert len(records) > 1


# ---------- 聚合还原 ----------

def test_aggregate_restores_context(indexer, retriever):
    paras = [f"段落{i}：" + "内容" * 200 for i in range(12)]  # 多块
    text = "\n\n".join(paras)
    indexer.index_document("d1", "标题", "src://doc", text)

    r = retriever.retrieve_context("段落3 内容", top_k=3)
    assert r.ok
    contexts = r.data["contexts"]
    assert len(contexts) == 1
    ctx = contexts[0]
    assert ctx.doc_id == "d1"
    assert ctx.chunk_count >= 2  # 跨块
    for p in paras:
        assert p in ctx.full_text  # 内容无丢失
