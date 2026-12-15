"""后台异步任务测试：提交即返回 / 轮询 / 幂等 / 失败 / 重试 / 恢复 / 堆积上限。"""
from __future__ import annotations

import time

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.enums import TaskStatus
from app.models import Base, TaskRecord
from app.tasks import InProcessExecutor, get_task, register, registry, submit
from app.tasks.service import execute_once

# 副作用追踪（线程安全：GIL 下 list.append 原子）
SIDE_EFFECTS: list = []
FLAKY: dict = {"n": 0}


def _counting_run(session, payload, progress_cb):
    SIDE_EFFECTS.append(payload.get("entity_id"))
    progress_cb(50)
    return {"ok": True}


def _failing_run(session, payload, progress_cb):
    raise RuntimeError("任务失败原因")


def _flaky_run(session, payload, progress_cb):
    FLAKY["n"] += 1
    if FLAKY["n"] < 3:
        raise RuntimeError(f"第 {FLAKY['n']} 次失败")
    return {"ok": True, "attempts": FLAKY["n"]}


def _slow_run(session, payload, progress_cb):
    time.sleep(0.5)
    return {"ok": True}


@pytest.fixture
def session_factory(tmp_path):
    db_path = tmp_path / "tasks.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False}, future=True)

    @event.listens_for(eng, "connect")
    def _fk(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(eng)
    return sessionmaker(bind=eng, expire_on_commit=False)


@pytest.fixture
def executor(session_factory):
    return InProcessExecutor(session_factory, backoff_base=0.01)


def _wait(session_factory, task_id, target_status, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = get_task(session_factory, task_id)
        if r.ok and r.data["status"] == target_status:
            return r.data
        time.sleep(0.02)
    return None


# ---------- 提交即返回 ----------

def test_submit_returns_immediately(executor, session_factory):
    register("slow_test", lambda p: f"slow:{p['entity_id']}", _slow_run, max_retries=1)
    start = time.time()
    r = submit(session_factory, executor, "slow_test", {"entity_id": "s"})
    elapsed = time.time() - start
    assert r.ok
    assert elapsed < 0.3  # 不阻塞
    assert r.data["task_id"]
    data = _wait(session_factory, r.data["task_id"], "done")
    assert data is not None and data["result"] == {"ok": True}


# ---------- 轮询状态 ----------

def test_poll_status(executor, session_factory):
    SIDE_EFFECTS.clear()
    register("counting_test", lambda p: f"count:{p['entity_id']}", _counting_run, max_retries=1)
    r = submit(session_factory, executor, "counting_test", {"entity_id": "e1"})
    data = _wait(session_factory, r.data["task_id"], "done")
    assert data is not None
    assert data["progress"] == 100
    assert data["status"] == "done"


# ---------- 幂等：副作用只执行一次 ----------

def test_idempotent_side_effect_once(executor, session_factory):
    SIDE_EFFECTS.clear()
    register("idem_test", lambda p: f"idem:{p['entity_id']}", _counting_run, max_retries=1)
    r1 = submit(session_factory, executor, "idem_test", {"entity_id": "e1"})
    r2 = submit(session_factory, executor, "idem_test", {"entity_id": "e1"})
    assert r1.data["task_id"] == r2.data["task_id"]  # 幂等：同一 task_id
    assert r2.data["created"] is False
    _wait(session_factory, r1.data["task_id"], "done")
    time.sleep(0.1)
    assert len(SIDE_EFFECTS) == 1  # 副作用只执行一次


# ---------- 失败：标 failed + 原因 ----------

def test_failure_marks_failed(executor, session_factory):
    register("failing_test", lambda p: f"fail:{p['entity_id']}", _failing_run, max_retries=3)
    r = submit(session_factory, executor, "failing_test", {"entity_id": "x"})
    data = _wait(session_factory, r.data["task_id"], "failed")
    assert data is not None
    assert data["error"] == "任务失败原因"
    assert data["attempts"] == 3  # 重试到上限


# ---------- 重试后成功 ----------

def test_retry_then_success(executor, session_factory):
    FLAKY["n"] = 0
    register("flaky_test", lambda p: f"flaky:{p['entity_id']}", _flaky_run, max_retries=3)
    r = submit(session_factory, executor, "flaky_test", {"entity_id": "y"})
    data = _wait(session_factory, r.data["task_id"], "done")
    assert data is not None
    assert data["attempts"] == 3  # 前 2 次失败重试，第 3 次成功


# ---------- worker 重启 → 可恢复 ----------

def test_pending_task_recoverable(session_factory):
    SIDE_EFFECTS.clear()
    register("recover_test", lambda p: f"rec:{p['entity_id']}", _counting_run, max_retries=1)
    s = session_factory()
    rec = TaskRecord(task_id="task_manual", idempotency_key="rec:zz", task_name="recover_test",
                     status=TaskStatus.pending, payload={"entity_id": "zz"})
    s.add(rec)
    s.commit()
    s.close()
    # worker 重启后拾取 pending 任务
    assert execute_once("task_manual", session_factory) == "done"
    assert len(SIDE_EFFECTS) == 1


# ---------- 队列堆积上限 ----------

def test_backlog_limit(executor, session_factory):
    register("bk_test", lambda p: f"bk:{p['entity_id']}", _slow_run, max_retries=1)
    r1 = submit(session_factory, executor, "bk_test", {"entity_id": "a"}, max_pending=1)
    assert r1.ok
    r2 = submit(session_factory, executor, "bk_test", {"entity_id": "b"}, max_pending=1)
    assert r2.ok is False  # 队列满，拒绝
    assert "队列已满" in r2.message


# ---------- 内置任务已注册 ----------

def test_builtin_handlers_registered():
    for name in ("batch_process", "notify_dispatch", "recognize"):
        assert registry.get(name) is not None
