"""多模态识别：数据结构与异常。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


class VisionError(Exception):
    """多模态识别基础异常。"""


class UnsupportedFormatError(VisionError):
    """不支持的文件格式。"""


class OversizeError(VisionError):
    """超出大小限制。"""


class RecognitionError(VisionError):
    """识别失败（降级链耗尽）。"""


@dataclass
class Recognition:
    """识别结果（结构化，含置信度与人工复核状态）。"""
    engine: str                 # ocr / vlm / document
    text: str
    confidence: float           # 0~1
    fields: dict = field(default_factory=dict)     # 结构化字段（规格/条码/瑕疵等）
    needs_review: bool = False  # 低置信度 → 人工复核
    degraded: bool = False      # 是否发生了引擎降级（OCR → VLM）
    error: Optional[str] = None  # 降级/失败原因（不静默）
    review_status: str = "pending"  # pending / reviewed

    def to_dict(self) -> dict:
        return {
            "engine": self.engine,
            "text": self.text,
            "confidence": self.confidence,
            "fields": self.fields,
            "needs_review": self.needs_review,
            "degraded": self.degraded,
            "error": self.error,
            "review_status": self.review_status,
        }
