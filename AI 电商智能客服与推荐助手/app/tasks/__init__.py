"""后台异步任务：提交即返回 + 任务表查询 + 幂等 + 指数退避重试。"""
from . import handlers  # noqa: F401 —— 注册内置任务
from .executors import CeleryExecutor, InProcessExecutor
from .registry import register
from .service import execute_once, get_task, submit

__all__ = [
    "CeleryExecutor",
    "InProcessExecutor",
    "execute_once",
    "get_task",
    "register",
    "submit",
]
