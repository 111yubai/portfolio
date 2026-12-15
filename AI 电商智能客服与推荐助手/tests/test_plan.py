"""多步任务计划（Plan Run）测试：拆解 / 推进 / 门停 / 作废 / 重试 / 断线恢复。"""
from __future__ import annotations

from app.plan import PlanRunner


def _runner():
    def decompose(goal):
        return [
            {"step": "s1", "skill": "query_order", "description": "查订单"},
            {"step": "s2", "skill": "handle_ticket", "description": "处理工单"},
            {"step": "s3", "skill": "chat", "description": "确认"},
        ]
    return PlanRunner(decompose_fn=decompose)


# ---------- 拆解：传目标 → 生成有序 steps ----------

def test_plan_task_decomposes(session):
    pr = _runner()
    r = pr.plan_task(session, "sess1", "退款订单 123")
    assert r["status"] == "running"
    assert [s["step"] for s in r["steps"]] == ["s1", "s2", "s3"]
    assert all(set(s) >= {"step", "skill", "description"} for s in r["steps"])


# ---------- 推进：步骤1完成 → 步骤2开始 ----------

def test_advance_steps_in_order(session):
    pr = _runner()
    plan_id = pr.plan_task(session, "sess1", "目标")["plan_id"]
    executed = []

    def execute(step):
        executed.append(step["step"])
        return {"done": step["step"]}

    assert pr.run_next_step(session, plan_id, execute)["step"] == "s1"
    assert pr.run_next_step(session, plan_id, execute)["step"] == "s2"
    r3 = pr.run_next_step(session, plan_id, execute)
    assert r3["step"] == "s3"
    assert r3["plan_status"] == "completed"
    assert executed == ["s1", "s2", "s3"]
    # 完成后再推进 → 报错
    assert pr.run_next_step(session, plan_id, execute)["status"] == "completed"


# ---------- 门停：确认门开着 → 不推进 ----------

def test_gate_open_pauses(session):
    pr = _runner()
    plan_id = pr.plan_task(session, "sess1", "目标")["plan_id"]
    executed = []

    def execute(step):
        executed.append(step["step"])
        return {}

    r = pr.run_next_step(session, plan_id, execute, gate_is_open=lambda s: True)
    assert r["status"] == "paused"
    assert executed == []  # 未推进

    pr.resume(session, plan_id)
    r2 = pr.run_next_step(session, plan_id, execute, gate_is_open=lambda s: False)
    assert r2["step"] == "s1"  # 门关后继续


# ---------- 作废：新计划 → 旧的 superseded ----------

def test_new_plan_supersedes_old(session):
    pr = _runner()
    r1 = pr.plan_task(session, "sess1", "目标1")
    r2 = pr.plan_task(session, "sess1", "目标2")
    assert pr.get_plan(session, r1["plan_id"]).status == "superseded"
    assert pr.get_plan(session, r2["plan_id"]).status == "running"
    # 同会话只有一个活跃计划
    assert pr.get_active_plan(session, "sess1").plan_id == r2["plan_id"]


# ---------- 步骤失败：最多重试 1 次 ----------

def test_step_failure_retry_once(session):
    pr = _runner()
    plan_id = pr.plan_task(session, "sess1", "目标")["plan_id"]
    calls = {"n": 0}

    def execute(step):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("临时失败")
        return {"ok": True}

    r = pr.run_next_step(session, plan_id, execute)
    assert r["status"] == "ok"
    assert calls["n"] == 2  # 初始 + 重试 1 次


def test_step_failure_exhausted(session):
    pr = _runner()
    plan_id = pr.plan_task(session, "sess1", "目标")["plan_id"]

    def execute(step):
        raise RuntimeError("一直失败")

    r = pr.run_next_step(session, plan_id, execute)
    assert r["status"] == "failed"
    assert r["retried"] is True
    assert "一直失败" in r["error"]
    # 失败后未推进
    assert pr.get_plan(session, plan_id).current_step == 0


# ---------- 断线 / 重启：paused 可恢复 ----------

def test_disconnect_pause_resume(session):
    pr = _runner()
    plan_id = pr.plan_task(session, "sess1", "目标")["plan_id"]
    pr.pause(session, plan_id)
    assert pr.get_plan(session, plan_id).status == "paused"
    pr.resume(session, plan_id)
    assert pr.get_plan(session, plan_id).status == "running"


def test_resync_marks_running_as_paused(session):
    pr = _runner()
    plan_id = pr.plan_task(session, "sess1", "目标")["plan_id"]
    assert pr.get_plan(session, plan_id).status == "running"
    pr.resync(session)  # 模拟重启
    assert pr.get_plan(session, plan_id).status == "paused"
