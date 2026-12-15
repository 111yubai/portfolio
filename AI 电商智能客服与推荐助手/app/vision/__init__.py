"""多模态输入：上传校验 → OCR/VLM 降级识别 → 异步任务 → 人工复核。"""
from .document import DocumentEngine, SimpleDocumentEngine
from .factory import get_recognizer
from .ocr import BaiduOCREngine, OCREngine
from .recognizer import Recognizer
from .review import review_recognition
from .storage import save_upload
from .types import (
    OversizeError,
    Recognition,
    RecognitionError,
    UnsupportedFormatError,
    VisionError,
)
from .validation import ALLOWED_EXTENSIONS, validate_and_route
from .vlm import LLMVLMEngine, VLMEngine

__all__ = [
    "ALLOWED_EXTENSIONS",
    "BaiduOCREngine",
    "DocumentEngine",
    "LLMVLMEngine",
    "OCREngine",
    "OversizeError",
    "Recognition",
    "RecognitionError",
    "Recognizer",
    "SimpleDocumentEngine",
    "UnsupportedFormatError",
    "VisionError",
    "VLMEngine",
    "get_recognizer",
    "review_recognition",
    "save_upload",
    "validate_and_route",
]
