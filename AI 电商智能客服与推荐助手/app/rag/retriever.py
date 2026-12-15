"""检索：两层（关键词初筛 + 向量精筛），embedding 失败降级关键词，按 doc_id 聚合还原上下文。"""
from __future__ import annotations

import math
from typing import Dict, List

from ..result import Result
from .embeddings import EmbeddingError, EmbeddingProvider
from .keyword import KeywordIndex
from .schemas import DocContext, SearchHit, chunk_id
from .store import VectorStore


def _cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class RAGRetriever:
    def __init__(
        self,
        store: VectorStore,
        embedder: EmbeddingProvider,
        keyword_index: KeywordIndex | None = None,
        prefilter_k: int = 20,
    ):
        self.store = store
        self.embedder = embedder
        self.keyword_index = keyword_index if keyword_index is not None else KeywordIndex()
        self.prefilter_k = prefilter_k

    def retrieve(self, query: str, top_k: int = 5) -> Result:
        """两层检索：关键词初筛 → 向量精筛；embedding 失败降级关键词。"""
        candidates = self.keyword_index.search(query, limit=self.prefilter_k)
        if not candidates:
            return Result.success([])  # 空库/无命中：返回空，不报错

        try:
            qvec = self.embedder.embed([query])[0]
        except EmbeddingError:
            return Result.success(self._keyword_hits(candidates, top_k))

        embs = self.store.get_embeddings([cid for cid, _ in candidates])
        scored: List[tuple] = []
        for cid, kw_score in candidates:
            vec = embs.get(cid)
            if vec is None:
                scored.append((cid, kw_score, "keyword"))
            else:
                scored.append((cid, _cosine(qvec, vec), "vector"))
        # 向量命中优先，其次按分数降序
        scored.sort(key=lambda x: (0 if x[2] == "vector" else 1, -x[1]))
        return Result.success(self._to_hits(scored[:top_k]))

    def _keyword_hits(self, candidates, top_k: int) -> List[SearchHit]:
        return self._to_hits([(cid, s, "keyword") for cid, s in candidates[:top_k]])

    def _to_hits(self, scored) -> List[SearchHit]:
        hits = []
        for cid, score, method in scored:
            rec = self.keyword_index.get(cid)
            if rec is None:
                continue
            hits.append(
                SearchHit(
                    chunk_id=cid, doc_id=rec.doc_id, chunk_index=rec.chunk_index,
                    title=rec.title, source=rec.source, text=rec.text,
                    score=round(float(score), 6), method=method,
                )
            )
        return hits

    def retrieve_context(self, query: str, top_k: int = 5) -> Result:
        """检索并按 doc_id 聚合，还原整篇上下文（跨块拼接），供引用展示。"""
        r = self.retrieve(query, top_k=top_k)
        if not r.ok:
            return r
        hits: List[SearchHit] = r.data

        grouped: Dict[str, List[SearchHit]] = {}
        for h in hits:
            grouped.setdefault(h.doc_id, []).append(h)

        contexts: List[DocContext] = []
        for doc_id, hs in grouped.items():
            chunks = self.store.get_doc_chunks(doc_id)
            full_text = "\n\n".join(c.text for c in chunks)
            contexts.append(
                DocContext(
                    doc_id=doc_id,
                    title=hs[0].title,
                    source=hs[0].source,
                    full_text=full_text,
                    chunk_count=len(chunks),
                    hit_chunk_indexes=sorted(h.chunk_index for h in hs),
                )
            )
        return Result.success({"hits": hits, "contexts": contexts})
