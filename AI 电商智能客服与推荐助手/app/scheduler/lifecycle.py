"""调度器生命周期：应用启动时创建并启动 BackgroundScheduler，关闭时优雅停止。"""
from __future__ import annotations

from ..db import SessionLocal
from .scheduler import build_scheduler

_scheduler = None


def start_scheduler():
    global _scheduler
    if _scheduler is None:
        _scheduler = build_scheduler(SessionLocal)
        _scheduler.start()
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
