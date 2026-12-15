"""统一知识库：FAQ + 售后政策 + 商品知识，持久化 ChromaDB + 多集合召回。

- 持久化：``CHROMA_PERSIST_DIR`` 非空时用 PersistentClient（重启不丢），空则内存（测试）。
- 幂等：每个集合按 doc_id 全量重建（replace），首次索引后进程重启直接复用持久化数据；
  内存关键词索引在每次进程启动时从 ChromaDB 拉回重建，避免「向量在、关键词丢」。
- 召回：跨 FAQ / policy / product 三集合，关键词初筛 + 向量精筛，失败降级关键词。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import CHROMA_PERSIST_DIR
from ..models import Category, KnowledgeSource, Product
from ..rag import (
    ChromaStore,
    ChunkRecord,
    DeterministicEmbedding,
    EmbeddingError,
    HttpEmbedding,
    KeywordIndex,
    RAGRetriever,
    chunk_text,
)
from .faq import FAQ_BY_SOURCE, FAQ_ITEMS

POLICY_PATH = Path(__file__).resolve().parent.parent.parent / "knowledge" / "policy.md"

COLLECTION_META = {
    "faq_knowledge": {"source_id": "src_faq", "kind": "faq"},
    "policy_knowledge": {"source_id": "src_policy", "kind": "policy"},
    "product_knowledge": {"source_id": "src_product", "kind": "product"},
}

# 单次 embedding 请求的最大文本数（text-embedding-v3 batch 上限为 10）
EMBED_BATCH_SIZE = 10


def _embedder():
    key = os.getenv("TEXT_EMBEDDING_API_KEY") or ""
    if key:
        return HttpEmbedding(
            model=os.getenv("TEXT_EMBEDDING_MODEL", "text-embedding-v3"),
            dimension=1024,
            api_key=key,
            base_url=os.getenv("TEXT_EMBEDDING_BASE_URL"),
        )
    return DeterministicEmbedding(1024)


def _policy_text() -> str:
    if POLICY_PATH.exists():
        return POLICY_PATH.read_text(encoding="utf-8")
    return ""


class _Collection:
    """一个 ChromaDB 集合 + 其内存关键词索引 + 检索器。"""

    def __init__(self, client, name: str, embedder):
        self.name = name
        self.embedder = embedder
        self.store = ChromaStore(collection_name=name, client=client)
        self.store.ensure_collection(embedder.dimension)
        self.keyword = KeywordIndex()
        self.retriever = RAGRetriever(self.store, embedder, self.keyword)
        self._rebuild_keyword()

    def _rebuild_keyword(self) -> None:
        """从持久化的向量库拉回所有块，重建内存关键词索引。"""
        self.keyword = KeywordIndex()
        self.keyword.add(self.store.get_all_chunks())
        self.retriever = RAGRetriever(self.store, self.embedder, self.keyword)

    def ensure(self, docs: List[tuple], force: bool = False) -> bool:
        """索引 docs（[(doc_id, title, source, text)]）；已持久化且非 force 则跳过，返回是否执行了索引。"""
        if not force and self.store.count() > 0:
            return False
        if self.store.count() > 0:
            self.store.reset()

        records: List[ChunkRecord] = []
        for doc_id, title, source, text in docs:
            for i, c in enumerate(chunk_text(text or "", 2048)):
                records.append(ChunkRecord(doc_id=doc_id, chunk_index=i, title=title, source=source, text=c))
        if records:
            self.keyword = KeywordIndex()
            self.keyword.add(records)
            try:
                # 分片嵌入：部分 provider（如 text-embedding-v3）单次 batch 上限 10
                embeddings = []
                for i in range(0, len(records), EMBED_BATCH_SIZE):
                    batch = records[i:i + EMBED_BATCH_SIZE]
                    embeddings.extend(self.embedder.embed([r.text for r in batch]))
                self.store.upsert(records, embeddings)
            except EmbeddingError:
                pass  # 嵌入失败：仅关键词索引兜底
            self.retriever = RAGRetriever(self.store, self.embedder, self.keyword)
        return True


class KnowledgeBase:
    def __init__(self):
        import chromadb

        if CHROMA_PERSIST_DIR:
            Path(CHROMA_PERSIST_DIR).mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
        else:
            self._client = chromadb.Client()
        self._embedder = _embedder()
        self._cols: dict[str, _Collection] = {}

    def _col(self, name: str) -> _Collection:
        if name not in self._cols:
            self._cols[name] = _Collection(self._client, name, self._embedder)
        return self._cols[name]

    def ensure(self, products: List[tuple], force: bool = False) -> dict:
        """确保三集合已索引，返回 {collection: 本次是否执行了索引}。"""
        indexed = {
            "faq_knowledge": self._col("faq_knowledge").ensure(
                [(f["source"], f["question"], f["source"], " ".join(f["keywords"]) + " " + f["answer"]) for f in FAQ_ITEMS],
                force=force,
            ),
            "policy_knowledge": self._col("policy_knowledge").ensure(
                [("policy_main", "售后政策", "policy_main", _policy_text())],
                force=force,
            ),
            "product_knowledge": self._col("product_knowledge").ensure(products, force=force),
        }
        return indexed

    def retrieve(self, query: str, top_k: int = 5) -> list[dict]:
        """跨集合召回，返回 [{text, title, source, source_type, score, method}]，按分数降序。"""
        hits: list[dict] = []
        for name, col in self._cols.items():
            r = col.retriever.retrieve(query, top_k=top_k)
            if not r.ok:
                continue
            for h in r.data:
                text = h.text
                # FAQ 命中还原为干净的答案原文（索引里带了关键词前缀）
                if name == "faq_knowledge" and h.source in FAQ_BY_SOURCE:
                    text = FAQ_BY_SOURCE[h.source]["answer"]
                hits.append({
                    "text": text, "title": h.title, "source": h.source,
                    "source_type": name, "score": float(h.score), "method": h.method,
                })
        hits.sort(key=lambda x: (0 if x["method"] == "vector" else 1, -x["score"]))
        return hits[:top_k]

    def counts(self) -> dict:
        return {name: col.store.count() for name, col in self._cols.items()}


# ---------- 单例 ----------
_kb: Optional[KnowledgeBase] = None


def get_knowledge_base() -> KnowledgeBase:
    global _kb
    if _kb is None:
        _kb = KnowledgeBase()
    return _kb


def _load_products(db: Session) -> List[tuple]:
    """从数据库生成商品知识文档（doc_id, title, source, text）。"""
    rows = db.execute(
        select(Product, Category).join(Category, Product.category_id == Category.id)
    ).all()
    docs = []
    for p, c in rows:
        tags = "、".join(p.tags or []) or "无"
        text = (f"商品：{p.name}（SKU {p.sku}），分类：{c.name}，价格 ¥{p.price} 元，"
                f"库存 {p.stock_quantity}，标签：{tags}，累计销量 {p.sales_count}。")
        docs.append((f"product_{p.sku}", p.name, f"product_{p.sku}", text))
    return docs


def _sync_source_status(db: Session, kb: KnowledgeBase) -> None:
    """索引后回写 knowledge_sources 的 embedding_count / status，保持状态真实。"""
    counts = kb.counts()
    rows = db.execute(select(KnowledgeSource)).scalars().all()
    for row in rows:
        name = next((name for name, m in COLLECTION_META.items() if m["source_id"] == row.source_id), None)
        if name is None:
            continue
        n = counts.get(name, 0)
        row.embedding_count = n
        row.status = "embedded" if n > 0 else "pending"
    db.commit()


def retrieve_knowledge(query: str, top_k: int = 5, db: Optional[Session] = None) -> list[dict]:
    """惰性确保已索引（首次索引、之后复用持久化数据），然后跨集合召回。"""
    kb = get_knowledge_base()
    products = _load_products(db) if db is not None else []
    kb.ensure(products, force=False)
    return kb.retrieve(query, top_k=top_k)


def rebuild_knowledge(db: Session) -> dict:
    """强制重建全部索引（商品变更后调用），并回写 knowledge_sources 状态。"""
    kb = get_knowledge_base()
    products = _load_products(db)
    kb.ensure(products, force=True)
    _sync_source_status(db, kb)
    return kb.counts()


def reindex_products(db: Session) -> dict:
    """商品增删改后，仅重建商品知识集合（FAQ/政策不变），并回写商品知识源状态。"""
    kb = get_knowledge_base()
    products = _load_products(db)
    kb._col("product_knowledge").ensure(products, force=True)
    _sync_source_status(db, kb)
    return kb.counts()
