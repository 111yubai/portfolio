"""识别编排：降级链 OCR → VLM → 报错（OCR 优先省钱）；低置信 → 人工复核。"""
from __future__ import annotations

from .types import Recognition, RecognitionError


class Recognizer:
    """多引擎识别器。

    - 图片：OCR 优先；OCR 失败或置信度 < 阈值 → 降级 VLM；两者都失败 → 报错（不静默）。
    - PDF：走文档解析引擎。
    - 最终置信度 < 阈值 → ``needs_review=True``。
    """

    def __init__(self, ocr, vlm, document=None, threshold: float = 0.85):
        self.ocr = ocr
        self.vlm = vlm
        self.document = document
        self.threshold = threshold

    def recognize(self, data: bytes, file_type: str = "image") -> Recognition:
        if file_type == "pdf":
            return self._document(data)
        return self._image(data)

    def _image(self, data: bytes) -> Recognition:
        ocr_result, ocr_err = self._try(self.ocr, data)
        if ocr_result is not None and ocr_result["confidence"] >= self.threshold:
            return Recognition(
                engine=self.ocr.name, text=ocr_result["text"],
                confidence=ocr_result["confidence"], fields=ocr_result.get("fields", {}),
            )

        vlm_result, vlm_err = self._try(self.vlm, data)
        if vlm_result is not None:
            ok = vlm_result["confidence"] >= self.threshold
            return Recognition(
                engine=self.vlm.name, text=vlm_result["text"], confidence=vlm_result["confidence"],
                fields=vlm_result.get("fields", {}), needs_review=not ok, degraded=True,
                error=(None if ok else "VLM 识别置信度过低"),
            )

        # OCR 有结果但低置信，且 VLM 降级失败 → 用 OCR 结果并标人工复核（不静默）
        if ocr_result is not None:
            return Recognition(
                engine=self.ocr.name, text=ocr_result["text"], confidence=ocr_result["confidence"],
                fields=ocr_result.get("fields", {}), needs_review=True,
                error=f"OCR 置信度过低；VLM 降级失败：{vlm_err}",
            )

        raise RecognitionError(f"OCR 失败：{ocr_err}；VLM 失败：{vlm_err}")

    def _document(self, data: bytes) -> Recognition:
        if self.document is None:
            raise RecognitionError("未配置文档解析引擎")
        result, err = self._try(self.document, data)
        if result is None:
            raise RecognitionError(f"文档解析失败：{err}")
        return Recognition(
            engine=self.document.name, text=result["text"], confidence=result["confidence"],
            fields=result.get("fields", {}), needs_review=result["confidence"] < self.threshold,
        )

    @staticmethod
    def _try(engine, data):
        try:
            return engine.recognize(data), None
        except Exception as e:  # noqa: BLE001 —— 引擎异常需逐级降级，不向上抛
            return None, str(e)
