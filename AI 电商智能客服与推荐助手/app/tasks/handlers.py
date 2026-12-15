"""内置长任务：批量处理 / 通知分发 / 识别（幂等键 = entity_id）。"""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from ..notify import NotificationDispatcher
from ..services.reviews import analyze_product
from ..vision import factory as vision_factory
from .registry import register


def _key(prefix: str):
    return lambda payload: f"{prefix}:{payload.get('entity_id') or payload.get('product_id')}"


def batch_process(session, payload, progress_cb) -> dict:
    """批量处理（如评价分析）：product_id 对应批量对象。"""
    product_id = payload.get("product_id")
    progress_cb(10)
    result = analyze_product(session, product_id)
    progress_cb(90)
    return result


def notify_dispatch(session, payload, progress_cb) -> dict:
    """通知分发（真实）：走 NotificationDispatcher（站内 + Email 双渠道，幂等 + 重试 + 脱敏）。"""
    recipients = payload.get("recipients", [])
    event = {
        "event_id": payload.get("event_id") or f"evt_{uuid4().hex[:8]}",
        "title": payload.get("title", ""),
        "content": payload.get("content", ""),
    }
    progress_cb(30)
    result = NotificationDispatcher().dispatch(session, event, recipients)
    progress_cb(90)
    # 已投递数 = 主渠道（站内）送达的收件人数（保证不丢）
    inbox_sent = {r["user"] for r in result["results"]
                  if r.get("channel") == "inbox" and r.get("status") == "sent"}
    return {"dispatched": len(inbox_sent), "results": result["results"]}


def recognize(session, payload, progress_cb) -> dict:
    """识别（真实）：OCR → VLM 降级链，读 file_path 或 input。"""
    progress_cb(10)
    file_path = payload.get("file_path")
    if file_path:
        data = Path(file_path).read_bytes()
    else:
        raw = payload.get("input")
        if raw is None:
            raise ValueError("缺少 file_path 或 input")
        data = raw if isinstance(raw, bytes) else str(raw).encode("utf-8")
    recognizer = vision_factory.get_recognizer()
    progress_cb(40)
    result = recognizer.recognize(data, payload.get("file_type", "image"))
    progress_cb(90)
    return result.to_dict()


def vision_recognize(session, payload, progress_cb) -> dict:
    """多模态识别：读取落盘文件 → OCR/VLM 降级链识别（不静默）。"""
    progress_cb(10)
    file_path = payload.get("file_path")
    if not file_path:
        raise ValueError("缺少 file_path")
    data = Path(file_path).read_bytes()
    recognizer = vision_factory.get_recognizer()
    progress_cb(40)
    result = recognizer.recognize(data, payload.get("file_type", "image"))
    progress_cb(90)
    return result.to_dict()


register("batch_process", _key("batch"), batch_process, max_retries=3)
register("notify_dispatch", _key("notify"), notify_dispatch, max_retries=3)
register("recognize", _key("recognize"), recognize, max_retries=3)
register("vision_recognize", lambda p: f"vision:{p.get('file_path')}", vision_recognize, max_retries=1)
