"""文档（PDF）解析引擎。"""
from __future__ import annotations

import re

from .types import VisionError


class DocumentEngine:
    """文档引擎接口：``recognize(data) -> {'text','confidence','fields'}``，失败抛异常。"""
    name = "document"

    def recognize(self, data: bytes) -> dict:
        raise NotImplementedError


class SimpleDocumentEngine(DocumentEngine):
    """极简 PDF 文本抽取（无第三方库），抽取 ``(text) Tj`` 片段；抽取不到 → 低置信。"""
    name = "simple_document"

    def recognize(self, data: bytes) -> dict:
        if not data.startswith(b"%PDF"):
            raise VisionError("不是合法的 PDF 文件")
        chunks = re.findall(rb"\((.*?)\)\s*Tj", data, re.DOTALL)
        text = " ".join(c.decode("latin-1", errors="ignore") for c in chunks).strip()
        return {"text": text, "confidence": 0.9 if text else 0.0, "fields": {}}
