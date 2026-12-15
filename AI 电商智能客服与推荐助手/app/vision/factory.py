"""从配置构建识别器（生产链路）。测试可 monkeypatch ``get_recognizer`` 注入假引擎。"""
from __future__ import annotations

from ..config import BAIDU_OCR_API_KEY, BAIDU_OCR_SECRET_KEY, OCR_CONFIDENCE_THRESHOLD
from ..llm import build_client
from .document import SimpleDocumentEngine
from .ocr import BaiduOCREngine
from .recognizer import Recognizer
from .vlm import LLMVLMEngine

_recognizer = None


def get_recognizer() -> Recognizer:
    """构建（并缓存）生产识别器：百度 OCR + 视觉链 VLM + 文档解析。"""
    global _recognizer
    if _recognizer is None:
        ocr = BaiduOCREngine(BAIDU_OCR_API_KEY, BAIDU_OCR_SECRET_KEY)
        vlm = LLMVLMEngine(build_client())
        doc = SimpleDocumentEngine()
        _recognizer = Recognizer(ocr, vlm, doc, threshold=OCR_CONFIDENCE_THRESHOLD)
    return _recognizer
