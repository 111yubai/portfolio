"""定时任务调度测试：触发 / 失败隔离 / 幂等 / 触发配置 / 到点执行 / 时区。"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.enums import SchedulerRunStatus
from app.models import Base, SchedulerRun
from app.scheduler import TZ, build_scheduler, register, run_job

SIDE_EFFECTS: list = []


def _counting(session, now):
    SIDE_EFFECTS.append(now)
    return {"ok": True}


def _failing(session, now):
    raise RuntimeError("预警扫描失败")


def _fixed_now():
    return datetime(2026, 12, 12, 8, 0, tzinfo=ZoneInfo("Asia/Shanghai"))


@pytest.fixture
def session_factory(tmp_path):
    db_path = tmp_path / "sched.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False}, future=True)

    @event.listens_for(eng, "connect")
    def _fk(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(eng)
    return sessionmaker(bind=eng, expire_on_commit=False)


# ---------- 触发（手动触发 + 到点执行） ----------

def test_manual_trigger_executes(session_factory):
    SIDE_EFFECTS.clear()
    register("count_job", _counting, lambda now: f"count:{now:%Y-%m-%dT%H}")
    r = run_job(session_factory, "count_job", now=_fixed_now())
    assert r.ok
    assert r.data["job"] == "count_job"
    assert len(SIDE_EFFECTS) == 1


def test_scheduler_fires(session_factory):
    SIDE_EFFECTS.clear()
    register("fire_job", _counting, lambda now: f"fire:{now:%Y-%m-%dT%H}")
    config = {"timezone": "Asia/Shanghai", "jobs": [{"name": "fire_job", "trigger": "interval", "seconds": 0.1}]}
    sched = build_scheduler(session_factory, config=config)
    sched.start()
    try:
        deadline = time.time() + 3
        while time.time() < deadline and not SIDE_EFFECTS:
            time.sleep(0.05)
    finally:
        sched.shutdown(wait=False)
    assert len(SIDE_EFFECTS) >= 1  # 到点触发


# ---------- 失败隔离：记日志 + 不拖垮 ----------

def test_failure_isolated(session_factory):
    register("fail_job", _failing, lambda now: f"fail:{now:%Y-%m-%dT%H}")
    r = run_job(session_factory, "fail_job", now=_fixed_now())
    assert r.ok is False
    assert "预警扫描失败" in r.message

    s = session_factory()
    rec = s.execute(select(SchedulerRun)).scalars().first()
    s.close()
    assert rec.status == SchedulerRunStatus.failed
    assert rec.error == "预警扫描失败"

    # 失败后其他任务仍可执行（调度器不拖垮）
    SIDE_EFFECTS.clear()
    register("ok_job", _counting, lambda now: f"ok:{now:%Y-%m-%dT%H}")
    assert run_job(session_factory, "ok_job", now=_fixed_now()).ok


# ---------- 幂等：重复触发副作用一次 ----------

def test_idempotent_side_effect_once(session_factory):
    SIDE_EFFECTS.clear()
    register("idem_job", _counting, lambda now: f"idem:{now:%Y-%m-%dT%H}")
    now = _fixed_now()
    r1 = run_job(session_factory, "idem_job", now=now)
    r2 = run_job(session_factory, "idem_job", now=now)
    assert r1.ok and r2.ok
    assert r2.data["skipped"] is True
    assert len(SIDE_EFFECTS) == 1  # 副作用只执行一次


def test_force_rerun_bypasses_idempotency(session_factory):
    SIDE_EFFECTS.clear()
    register("force_job", _counting, lambda now: f"force:{now:%Y-%m-%dT%H}")
    now = _fixed_now()
    run_job(session_factory, "force_job", now=now)
    run_job(session_factory, "force_job", now=now, force=True)  # 手动强制触发
    assert len(SIDE_EFFECTS) == 2


# ---------- 触发配置化 + 时区 ----------

def test_scheduler_trigger_config(session_factory):
    sched = build_scheduler(session_factory)
    daily = sched.get_job("daily_report")
    alert = sched.get_job("alert_scan")
    assert daily is not None and alert is not None
    assert isinstance(daily.trigger, CronTrigger)
    assert isinstance(alert.trigger, IntervalTrigger)
    assert alert.trigger.interval.total_seconds() == 3600  # 每小时
    # 触发时间写在配置（jobs.json），不硬编码
    cfg = json.loads((Path(__file__).resolve().parent.parent / "app" / "scheduler" / "jobs.json").read_text(encoding="utf-8"))
    daily_cfg = [j for j in cfg["jobs"] if j["name"] == "daily_report"][0]
    assert daily_cfg["hour"] == 8
    assert daily_cfg["minute"] == 0


def test_timezone():
    assert str(TZ) == "Asia/Shanghai"
