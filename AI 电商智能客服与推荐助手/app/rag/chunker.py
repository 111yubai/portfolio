"""文档分块：按段落切，每块 ≤ chunk_size，存储块干净不重叠（可无损聚合还原全文）。

overlap 不写入存储块；它用于 embedding 阶段拼接上一块尾缀做上下文（见 indexer）。
"""
from __future__ import annotations

import re
from typing import List

_PARA_SPLIT = re.compile(r"\n\s*\n")


def _split_hard(text: str, chunk_size: int) -> List[str]:
    """单段超过 chunk_size 时按固定窗口硬切（干净不重叠，不丢内容）。"""
    return [text[i:i + chunk_size] for i in range(0, len(text), chunk_size)]


def chunk_text(text: str, chunk_size: int = 2048) -> List[str]:
    """按段落贪心合并切块，保证每块 ≤ chunk_size 且不丢内容。"""
    if chunk_size <= 0:
        raise ValueError(f"chunk_size({chunk_size}) 必须 > 0")
    text = (text or "").strip()
    if not text:
        return []

    paragraphs = [p.strip() for p in _PARA_SPLIT.split(text) if p.strip()]
    if not paragraphs:
        paragraphs = [text]

    chunks: List[str] = []
    current = ""
    for p in paragraphs:
        if len(p) > chunk_size:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_hard(p, chunk_size))
            continue
        if not current:
            current = p
        elif len(current) + 2 + len(p) <= chunk_size:
            current = current + "\n\n" + p
        else:
            chunks.append(current)
            current = p
    if current:
        chunks.append(current)

    # 防御性截断：任何残留超限块截断到 chunk_size（超长段已提前硬切，不丢整篇）
    return [c[:chunk_size] for c in chunks if c]
