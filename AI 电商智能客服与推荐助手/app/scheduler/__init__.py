"""定时任务调度：APScheduler + 配置化触发 + 幂等执行 + 失败隔离。"""
from . import jobs  # noqa: F401 —— 注册内置任务
from .jobs import get, register
from .scheduler import TZ, build_scheduler, run_job

__all__ = ["TZ", "build_scheduler", "get", "register", "run_job"]
