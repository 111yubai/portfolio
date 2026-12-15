"""任务执行器：进程内（线程 + 指数退避）与 Celery（生产 transport）。"""
from __future__ import annotations

import threading
import time
from typing import Callable

from .service import execute_once


class InProcessExecutor:
    """进程内线程执行器（开发/测试），指数退避重试，最多 max_retries 次（由 core 控制）。"""

    def __init__(self, session_factory: Callable, backoff_base: float = 2.0):
        self.session_factory = session_factory
        self.backoff_base = backoff_base

    def enqueue(self, task_id: str) -> None:
        threading.Thread(target=self._run, args=(task_id,), daemon=True).start()

    def _run(self, task_id: str) -> None:
        delay = self.backoff_base
        while True:
            outcome = execute_once(task_id, self.session_factory)
            if outcome == "retry":
                time.sleep(delay)
                delay *= self.backoff_base  # 指数退避
            else:
                break


class CeleryExecutor:
    """Celery 执行器（生产），经 Redis broker 投递，重试由 Celery self.retry 处理。"""

    def enqueue(self, task_id: str) -> None:
        from .worker import run_task

        run_task.delay(task_id)
