"""后台异步任务管理器（大文件导入走线程 + 进度查询）。"""
from __future__ import annotations

import threading
import uuid
from typing import Any, Callable, Optional


class TaskManager:
    """进程内异步任务注册表：submit 返回 task_id，get 查询状态/进度/结果。"""

    def __init__(self):
        self._tasks: dict = {}
        self._lock = threading.Lock()

    def submit(self, fn: Callable[[Callable[[int], None]], Any]) -> str:
        task_id = uuid.uuid4().hex[:16]
        with self._lock:
            self._tasks[task_id] = {"status": "pending", "progress": 0, "result": None, "error": None}

        def _run() -> None:
            with self._lock:
                self._tasks[task_id]["status"] = "running"

            def progress(p: int) -> None:
                with self._lock:
                    self._tasks[task_id]["progress"] = p

            try:
                result = fn(progress)
                with self._lock:
                    self._tasks[task_id]["status"] = "success"
                    self._tasks[task_id]["result"] = result
                    self._tasks[task_id]["progress"] = 100
            except Exception as e:  # 任务内异常不裸抛，记入状态
                with self._lock:
                    self._tasks[task_id]["status"] = "failed"
                    self._tasks[task_id]["error"] = str(e)

        threading.Thread(target=_run, daemon=True).start()
        return task_id

    def get(self, task_id: str) -> Optional[dict]:
        with self._lock:
            t = self._tasks.get(task_id)
            return dict(t) if t else None


# 模块级单例
task_manager = TaskManager()


def import_products_csv_async(session_factory, csv_text: str, operator: Optional[str] = None) -> str:
    """后台异步导入商品 CSV，返回 task_id，可用 task_manager.get(task_id) 查进度。"""
    from .importers import import_products_csv

    def run(progress_callback: Callable[[int], None]):
        session = session_factory()
        try:
            return import_products_csv(session, csv_text, progress_callback=progress_callback, operator=operator)
        finally:
            session.close()

    return task_manager.submit(run)
