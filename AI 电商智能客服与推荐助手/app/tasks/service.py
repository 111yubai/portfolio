"""后台任务核心：提交（幂等）→ 执行（幂等 + 重试 + 状态）→ 查询。框架无关。"""
from __future__ import annotations

from typing import Callable, Optional
from uuid import uuid4

from sqlalchemy import func, select

from ..enums import TaskStatus
from ..models import TaskRecord
from ..result import NOT_FOUND, VALIDATION_ERROR, Result
from . import registry


def submit(
    session_factory: Callable,
    executor,
    task_name: str,
    payload: dict,
    idempotency_key: Optional[str] = None,
    max_pending: Optional[int] = None,
) -> Result:
    """提交任务：幂等键去重，立即返回 task_id（不阻塞执行）。

    max_pending：队列堆积上限，超过则拒绝，防止无限增长。
    """
    handler = registry.get(task_name)
    if handler is None:
        return Result.failure(VALIDATION_ERROR, f"未知任务：{task_name}")
    key = idempotency_key or handler.key(payload)
    session = session_factory()
    try:
        if max_pending is not None:
            backlog = session.execute(
                select(func.count()).select_from(TaskRecord).where(
                    TaskRecord.status.in_((TaskStatus.pending, TaskStatus.running))
                )
            ).scalar_one()
            if backlog >= max_pending:
                return Result.failure(VALIDATION_ERROR, f"队列已满（积压 {backlog} ≥ {max_pending}）")
        existing = session.execute(
            select(TaskRecord).where(TaskRecord.idempotency_key == key)
        ).scalar_one_or_none()
        created = False
        if existing is not None:
            if existing.status in (TaskStatus.pending, TaskStatus.running, TaskStatus.done):
                # 幂等：已存在且未失败 → 返回已有任务，不重复投递
                return Result.success({
                    "task_id": existing.task_id, "status": existing.status.value, "created": False,
                })
            # 失败后允许重试：复用记录，重置状态
            existing.status = TaskStatus.pending
            existing.attempts = 0
            existing.error = None
            existing.progress = 0
            task_id = existing.task_id
            session.commit()
        else:
            rec = TaskRecord(
                task_id=f"task_{uuid4().hex[:12]}", idempotency_key=key,
                task_name=task_name, status=TaskStatus.pending,
                payload=payload, max_retries=handler.max_retries,
            )
            session.add(rec)
            session.commit()
            task_id = rec.task_id
            created = True
        executor.enqueue(task_id)
        return Result.success({"task_id": task_id, "status": TaskStatus.pending.value, "created": created})
    finally:
        session.close()


def get_task(session_factory: Callable, task_id: str) -> Result:
    session = session_factory()
    try:
        rec = session.execute(select(TaskRecord).where(TaskRecord.task_id == task_id)).scalar_one_or_none()
        if rec is None:
            return Result.failure(NOT_FOUND, f"任务 {task_id} 不存在")
        return Result.success({
            "task_id": rec.task_id, "status": rec.status.value, "progress": rec.progress,
            "result": rec.result, "error": rec.error, "attempts": rec.attempts,
        })
    finally:
        session.close()


def execute_once(task_id: str, session_factory: Callable) -> str:
    """执行一次（幂等单元）。返回 'done' / 'failed' / 'retry' / 'missing'。"""
    session = session_factory()
    try:
        rec = session.execute(select(TaskRecord).where(TaskRecord.task_id == task_id)).scalar_one_or_none()
        if rec is None:
            return "missing"
        if rec.status == TaskStatus.done:
            return "done"  # 幂等：已执行完成，副作用不再执行
        rec.status = TaskStatus.running
        rec.attempts += 1
        session.commit()

        handler = registry.get(rec.task_name)
        if handler is None:
            rec.status = TaskStatus.failed
            rec.error = f"未知任务：{rec.task_name}"
            session.commit()
            return "failed"

        def progress(p: int) -> None:
            rec.progress = p
            session.commit()

        try:
            result = handler.run(session, rec.payload or {}, progress)
            rec.status = TaskStatus.done
            rec.result = result
            rec.progress = 100
            session.commit()
            return "done"
        except Exception as e:  # 任务异常：可重试则重试，否则 failed
            session.rollback()
            rec = session.execute(select(TaskRecord).where(TaskRecord.task_id == task_id)).scalar_one_or_none()
            if rec is None:
                return "missing"
            if rec.attempts < rec.max_retries:
                rec.status = TaskStatus.pending
                rec.error = str(e)
                session.commit()
                return "retry"
            rec.status = TaskStatus.failed
            rec.error = str(e)
            session.commit()
            return "failed"
    finally:
        session.close()
