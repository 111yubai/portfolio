"""上传文件落盘。"""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from ..config import UPLOAD_DIR


def save_upload(content: bytes, filename: str, base_dir: str | None = None) -> str:
    """保存上传文件，返回落盘路径。``base_dir`` 可覆盖默认 ``UPLOAD_DIR``（测试用）。"""
    base = Path(base_dir or UPLOAD_DIR)
    base.mkdir(parents=True, exist_ok=True)
    ext = Path(filename).suffix or ""
    stored = base / f"{uuid4().hex}{ext}"
    stored.write_bytes(content)
    return str(stored)
