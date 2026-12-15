"""人工复核：修正识别结果。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..enums import TaskStatus
from ..models import TaskRecord
from ..result import NOT_FOUND, VALIDATION_ERROR, Result


def review_recognition(session: Session, task_id: str, corrections: dict, reviewer_id: int) -> Result:
    """人工修正识别结果：合并 corrections 到 fields，标 reviewed，撤 needs_review。"""
    rec = session.execute(select(TaskRecord).where(TaskRecord.task_id == task_id)).scalar_one_or_none()
    if rec is None:
        return Result.failure(NOT_FOUND, f"任务 {task_id} 不存在")
    if rec.status != TaskStatus.done:
        return Result.failure(VALIDATION_ERROR, f"任务 {task_id} 未完成（当前 {rec.status.value}）")
    result = dict(rec.result or {})
    fields = dict(result.get("fields") or {})
    fields.update(corrections or {})
    result["fields"] = fields
    result["needs_review"] = False
    result["review_status"] = "reviewed"
    result["reviewed_by"] = reviewer_id
    rec.result = result
    session.commit()
    return Result.success({"task_id": task_id, "review_status": "reviewed", "fields": fields})
