"""Celery 任务：包装 core.execute_once，重试走 self.retry（指数退避）。"""
from __future__ import annotations

from ..db import SessionLocal
from .celery_app import celery_app
from .service import execute_once


@celery_app.task(bind=True, max_retries=3)
def run_task(self, task_id: str) -> str:
    outcome = execute_once(task_id, SessionLocal)
    if outcome == "retry":
        raise self.retry(countdown=2 ** self.request.retries)
    return outcome
