"""长期记忆：ChromaDB 向量存储（复用 ChromaStore + 环境 embedding）。

- 持久化：``CHROMA_PERSIST_DIR`` 非空时用 PersistentClient（重启不丢），空则内存（测试）。
- embedding：有 TEXT_EMBEDDING_API_KEY 走 text-embedding-v3，否则确定性哈希兜底。
"""
from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

from ..config import CHROMA_PERSIST_DIR
from ..rag import ChromaStore, ChunkRecord, DeterministicEmbedding, HttpEmbedding


def _build_store() -> ChromaStore:
    import chromadb

    if CHROMA_PERSIST_DIR:
        Path(CHROMA_PERSIST_DIR).mkdir(parents=True, exist_ok=True)
        client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
    else:
        client = chromadb.Client()
    return ChromaStore(collection_name="memory", client=client)


def _build_embedder():
    key = os.getenv("TEXT_EMBEDDING_API_KEY") or ""
    if key:
        return HttpEmbedding(
            model=os.getenv("TEXT_EMBEDDING_MODEL", "text-embedding-v3"),
            dimension=1024,
            api_key=key,
            base_url=os.getenv("TEXT_EMBEDDING_BASE_URL"),
        )
    return DeterministicEmbedding(1024)


class LongTermMemory:
    """长期记忆：``store_long_term`` 存向量，``search_long_term`` 按相似度检索。"""

    def __init__(self, store=None, embedder=None):
        self.store = store or _build_store()
        self.embedder = embedder or _build_embedder()

    def store_long_term(self, text: str, metadata: dict | None = None) -> str:
        """存储一条长期记忆，返回其 ID。"""
        self.store.ensure_collection(self.embedder.dimension)
        emb = self.embedder.embed([text])[0]
        meta = dict(metadata or {})
        mem_id = str(meta.pop("id", None) or uuid4())
        rec = ChunkRecord(
            doc_id=mem_id, chunk_index=0,
            title=meta.pop("title", ""), source=meta.pop("source", ""),
            text=text, metadata=meta,
        )
        self.store.upsert([rec], [emb])
        return mem_id

    def search_long_term(self, query: str, top_k: int = 5):
        """按语义检索 top_k 条长期记忆。"""
        self.store.ensure_collection(self.embedder.dimension)
        qvec = self.embedder.embed([query])[0]
        return self.store.query(qvec, top_k=top_k)


_long_term: LongTermMemory | None = None


def get_long_term() -> LongTermMemory:
    """返回长期记忆存储单例。"""
    global _long_term
    if _long_term is None:
        _long_term = LongTermMemory()
    return _long_term
