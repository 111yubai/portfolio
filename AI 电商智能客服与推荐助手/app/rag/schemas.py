"""RAG 数据结构。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class ChunkRecord:
    """一个切块及其元数据（metadata 写全）。"""
    doc_id: str
    chunk_index: int
    title: str
    source: str
    text: str
    metadata: dict = field(default_factory=dict)  # 附加元数据（如长期记忆的原始 metadata）


@dataclass
class SearchHit:
    """单条检索命中块，携带相似度分数与来源，供引用展示。"""
    chunk_id: str
    doc_id: str
    chunk_index: int
    title: str
    source: str
    text: str
    score: float
    method: str  # "vector" | "keyword"


@dataclass
class DocContext:
    """按 doc_id 聚合还原的上下文。"""
    doc_id: str
    title: str
    source: str
    full_text: str
    chunk_count: int
    hit_chunk_indexes: List[int] = field(default_factory=list)


def chunk_id(doc_id: str, chunk_index: int) -> str:
    """稳定且幂等的块 ID：同 doc_id+chunk_index 永远同 ID，重复索引不产生新 ID。"""
    return f"{doc_id}::{chunk_index:06d}"
