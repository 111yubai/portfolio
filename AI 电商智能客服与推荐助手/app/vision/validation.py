"""上传校验与路由：格式/大小校验 + PDF→文档解析、图片→OCR。"""
from __future__ import annotations

from pathlib import Path

from .types import OversizeError, UnsupportedFormatError

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
PDF_EXTENSIONS = {".pdf"}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | PDF_EXTENSIONS

DEFAULT_MAX_SIZE = 5 * 1024 * 1024  # 5MB


def validate_and_route(filename: str, content: bytes, max_size: int = DEFAULT_MAX_SIZE) -> str:
    """校验文件名与大小，返回 file_type（``image`` / ``pdf``）。失败抛异常。"""
    ext = Path(filename).suffix.lower() if filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise UnsupportedFormatError(
            f"不支持的文件格式：{ext or '(无扩展名)'}，仅支持 {sorted(ALLOWED_EXTENSIONS)}"
        )
    if not content:
        raise UnsupportedFormatError("文件内容为空")
    if len(content) > max_size:
        raise OversizeError(f"文件大小 {len(content)} 字节超过上限 {max_size} 字节")
    return "pdf" if ext in PDF_EXTENSIONS else "image"
