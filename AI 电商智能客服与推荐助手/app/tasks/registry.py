"""任务注册表：task_name → 处理器（幂等键构建 + 执行函数 + 重试上限）。"""
from __future__ import annotations

from typing import Any, Callable, Optional

_REGISTRY: dict = {}


class TaskHandler:
    def __init__(self, name: str, key: Callable[[dict], str], run: Callable, max_retries: int = 3):
        self.name = name
        self.key = key
        self.run = run
        self.max_retries = max_retries


def register(name: str, key: Callable[[dict], str], run: Callable, max_retries: int = 3) -> None:
    _REGISTRY[name] = TaskHandler(name, key, run, max_retries)


def get(name: str) -> Optional[TaskHandler]:
    return _REGISTRY.get(name)


def clear() -> None:
    _REGISTRY.clear()
