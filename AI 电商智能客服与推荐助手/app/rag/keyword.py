"""纯 Python 关键词倒排索引：向量检索的初筛 + embedding 失败时的兜底。"""
from __future__ import annotations

import math
from typing import Dict, List, Set, Tuple

from .schemas import ChunkRecord, chunk_id
from .textutil import tokenize


class KeywordIndex:
    """倒排索引 + TF-IDF 打分，不依赖任何外部库。"""

    def __init__(self):
        self._docs: Dict[str, ChunkRecord] = {}
        self._inverted: Dict[str, Set[str]] = {}

    # ---- 写入 ----
    def add(self, records: List[ChunkRecord]) -> None:
        for r in records:
            cid = chunk_id(r.doc_id, r.chunk_index)
            self._docs[cid] = r
            for tok in set(tokenize(r.text)):
                self._inverted.setdefault(tok, set()).add(cid)

    def remove_doc(self, doc_id: str) -> None:
        for cid in [c for c, r in self._docs.items() if r.doc_id == doc_id]:
            self._remove_id(cid)

    def _remove_id(self, cid: str) -> None:
        r = self._docs.pop(cid, None)
        if r is None:
            return
        for tok in set(tokenize(r.text)):
            bucket = self._inverted.get(tok)
            if bucket:
                bucket.discard(cid)
                if not bucket:
                    self._inverted.pop(tok, None)

    # ---- 查询 ----
    def search(self, query: str, limit: int = 20) -> List[Tuple[str, float]]:
        """返回 [(chunk_id, score)]，按分数降序。空库/无命中返回 []。"""
        tokens = tokenize(query)
        if not tokens or not self._docs:
            return []
        n = len(self._docs)
        scores: Dict[str, float] = {}
        for tok in set(tokens):
            ids = self._inverted.get(tok)
            if not ids:
                continue
            idf = math.log(1.0 + n / len(ids))
            for cid in ids:
                tf = 1.0 + math.log(self._tf(cid, tok))
                scores[cid] = scores.get(cid, 0.0) + idf * tf
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        return ranked[:limit]

    def _tf(self, cid: str, tok: str) -> int:
        return tokenize(self._docs[cid].text).count(tok)

    def get(self, cid: str) -> ChunkRecord | None:
        return self._docs.get(cid)

    def all_ids(self) -> List[str]:
        return list(self._docs.keys())

    def __len__(self) -> int:
        return len(self._docs)
