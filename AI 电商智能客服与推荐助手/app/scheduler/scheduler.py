"""APScheduler 调度器：触发配置化 + 幂等执行 + 失败隔离 + 手动触发。"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select

from ..enums import SchedulerRunStatus
from ..models import SchedulerRun
from ..result import INTERNAL_ERROR, Result
from . import jobs

log = logging.getLogger(__name__)

TZ = ZoneInfo("Asia/Shanghai")
_CONFIG_PATH = Path(__file__).parent / "jobs.json"


def _load_config() -> dict:
    return json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))


def run_job(session_factory, job_name: str, now: datetime | None = None, force: bool = False) -> Result:
    """执行一次定时任务：幂等（按周期键去重）+ 失败隔离（记日志、不抛出）+ 记录执行结果。

    force=True 时跳过幂等去重（手动触发/调试用）。
    """
    job = jobs.get(job_name)
    if job is None:
        return Result.failure("NOT_FOUND", f"未知定时任务：{job_name}")
    now = now or datetime.now(TZ)
    idem_key = job.key(now)
    session = session_factory()
    try:
        existing = session.execute(
            select(SchedulerRun).where(SchedulerRun.idempotency_key == idem_key)
        ).scalar_one_or_none()
        if existing is not None and not force:
            return Result.success({"job": job_name, "skipped": True, "reason": "本周期已执行"})

        try:
            result = job.run(session, now)
            session.commit()  # 提交任务副作用
            rec = session.execute(
                select(SchedulerRun).where(SchedulerRun.idempotency_key == idem_key)
            ).scalar_one_or_none() or SchedulerRun(job_name=job_name, idempotency_key=idem_key)
            rec.status = SchedulerRunStatus.success
            rec.error = None
            session.add(rec)
            session.commit()
            return Result.success({"job": job_name, "result": result})
        except Exception as e:
            session.rollback()
            log.exception("定时任务 %s 失败", job_name)  # 失败记日志，不静默
            rec = session.execute(
                select(SchedulerRun).where(SchedulerRun.idempotency_key == idem_key)
            ).scalar_one_or_none() or SchedulerRun(job_name=job_name, idempotency_key=idem_key)
            rec.status = SchedulerRunStatus.failed
            rec.error = str(e)
            session.add(rec)
            session.commit()
            return Result.failure(INTERNAL_ERROR, f"任务 {job_name} 失败：{e}")
    except Exception as e:  # 兜底：run_job 永不抛出，调度器不因任务崩溃
        log.exception("定时任务 %s 执行异常", job_name)
        return Result.failure(INTERNAL_ERROR, f"任务 {job_name} 异常：{e}")
    finally:
        session.close()


def _make_trigger(jc: dict, tz: ZoneInfo):
    kind = jc.get("trigger")
    if kind == "cron":
        return CronTrigger(hour=jc.get("hour"), minute=jc.get("minute", 0), timezone=tz)
    if kind == "interval":
        kwargs = {k: jc[k] for k in ("seconds", "minutes", "hours", "days", "weeks") if jc.get(k) is not None}
        return IntervalTrigger(timezone=tz, **kwargs)
    raise ValueError(f"未知触发类型：{kind}")


def build_scheduler(session_factory, config: dict | None = None) -> BackgroundScheduler:
    """按配置构建调度器；每个任务用 run_job 包装（失败隔离）。"""
    config = config or _load_config()
    tz = ZoneInfo(config.get("timezone", "Asia/Shanghai"))
    scheduler = BackgroundScheduler(timezone=tz)
    for jc in config.get("jobs", []):
        name = jc["name"]
        scheduler.add_job(
            lambda n=name: run_job(session_factory, n),
            trigger=_make_trigger(jc, tz),
            id=name,
            replace_existing=True,
        )
    return scheduler
