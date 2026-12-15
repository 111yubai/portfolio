"""建索引：分块 → embedding → 入库（replace/append 两种模式，幂等）。

embedding 失败时降级为「仅关键词索引」，禁止裸抛异常。
"""
from __future__ import annotations

from typing import List

from ..result import INTERNAL_ERROR, Result
from .chunker import chunk_text
from .embeddings import EmbeddingError, EmbeddingProvider
from .keyword import KeywordIndex
from .schemas import ChunkRecord
from .store import VectorStore


class RAGIndexer:
    def __init__(
        self,
        store: VectorStore,
        embedder: EmbeddingProvider,
        keyword_index: KeywordIndex | None = None,
        chunk_size: int = 2048,
        overlap: int = 200,
    ):
        self.store = store
        self.embedder = embedder
        self.keyword_index = keyword_index if keyword_index is not None else KeywordIndex()
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.store.ensure_collection(embedder.dimension)

    def _max_chunk_index(self, doc_id: str) -> int:
        chunks = self.store.get_doc_chunks(doc_id)
        return max((c.chunk_index for c in chunks), default=-1)

    def index_document(
        self,
        doc_id: str,
        title: str,
        source: str,
        text: str,
        mode: str = "replace",
    ) -> Result:
        """索引一篇文档。

        mode="replace"：按 doc_id 全量删除后重建（幂等）。
        mode="append"：保留旧块，chunk_index 顺延追加。
        """
        if mode not in ("replace", "append"):
            return Result.failure(INTERNAL_ERROR, f"非法 mode：{mode}（只支持 replace/append）")

        chunks = chunk_text(text, self.chunk_size)
        if mode == "replace":
            self.store.delete_by_doc(doc_id)
            self.keyword_index.remove_doc(doc_id)
            start = 0
        else:
            start = self._max_chunk_index(doc_id) + 1

        records: List[ChunkRecord] = [
            ChunkRecord(doc_id=doc_id, chunk_index=start + i, title=title, source=source, text=c[: self.chunk_size])
            for i, c in enumerate(chunks)
        ]
        if not records:
            return Result.success({"doc_id": doc_id, "chunks": 0, "method": "none"})

        # 关键词索引始终写入（embedding 失败时仍可兜底检索）
        self.keyword_index.add(records)

        try:
            # overlap 用于 embedding 上下文：上一块尾缀 + 本块，存储块仍保持干净
            embeddings = self.embedder.embed(self._embed_texts(chunks))
            self.store.upsert(records, embeddings)
            method = "vector"
        except EmbeddingError:
            method = "keyword"  # 降级：仅关键词索引
        return Result.success({"doc_id": doc_id, "chunks": len(records), "method": method})

    def _embed_texts(self, chunks: List[str]) -> List[str]:
        """为每块拼上 overlap 尾缀作为 embedding 输入，提升跨块边界检索质量。"""
        texts: List[str] = []
        for i, c in enumerate(chunks):
            prefix = chunks[i - 1][-self.overlap:] if i > 0 and self.overlap > 0 else ""
            texts.append((prefix + "\n" + c) if prefix else c)
        return texts
