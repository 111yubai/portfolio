"""多步任务计划（Plan Run）：拆解目标为有序步骤，落库存活，门联动暂停。"""
from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional
from uuid import uuid4

from sqlalchemy import select

from .models import PlanRun

RUNNING = "running"
PAUSED = "paused"
COMPLETED = "completed"
SUPERSEDED = "superseded"
ACTIVE_STATUSES = (RUNNING, PAUSED)


def default_decompose(goal: str) -> list:
    """默认拆解：查询 → 处理 → 确认（每步声明要调的工具）。"""
    return [
        {"step": "query", "skill": "query_order", "description": f"查询与「{goal}」相关的信息"},
        {"step": "act", "skill": "handle_ticket", "description": f"执行「{goal}」的处理"},
        {"step": "confirm", "skill": "chat", "description": f"向用户确认「{goal}」的结果"},
    ]


class PlanRunner:
    """多步计划编排器（无内存态，状态在 PlanRun 表）。"""

    def __init__(self, decompose_fn: Optional[Callable[[str], list]] = None):
        self.decompose_fn = decompose_fn or default_decompose

    # ---------- 拆解 + 落库 ----------
    def plan_task(self, session, session_id: str, goal: str) -> dict:
        """拆解目标为有序步骤并落库；新计划作废旧活跃计划。"""
        self.supersede_active(session, session_id)
        steps = self.decompose_fn(goal)
        plan = PlanRun(
            plan_id=f"plan_{uuid4().hex[:12]}",
            session_id=session_id, goal=goal, steps=steps,
            status=RUNNING, current_step=0,
        )
        session.add(plan)
        session.commit()
        return {"plan_id": plan.plan_id, "goal": goal, "steps": steps, "status": RUNNING}

    def supersede_active(self, session, session_id: str) -> int:
        """同会话最多一个活跃计划：新计划作废旧计划（superseded）。"""
        active = session.execute(
            select(PlanRun).where(PlanRun.session_id == session_id, PlanRun.status.in_(ACTIVE_STATUSES))
        ).scalars().all()
        for p in active:
            p.status = SUPERSEDED
        if active:
            session.commit()
        return len(active)

    def get_plan(self, session, plan_id: str) -> Optional[PlanRun]:
        return session.execute(select(PlanRun).where(PlanRun.plan_id == plan_id)).scalar_one_or_none()

    def get_active_plan(self, session, session_id: str) -> Optional[PlanRun]:
        return session.execute(
            select(PlanRun).where(PlanRun.session_id == session_id, PlanRun.status.in_(ACTIVE_STATUSES))
        ).scalars().first()

    # ---------- 步骤执行（前一步完成才进下一步） ----------
    def run_next_step(self, session, plan_id: str, execute_fn: Callable,
                      gate_is_open: Optional[Callable] = None) -> dict:
        """执行当前步骤；成功后推进下一步。确认门开着时暂停推进。"""
        plan = self.get_plan(session, plan_id)
        if plan is None:
            return {"error": f"计划 {plan_id} 不存在"}
        if plan.status != RUNNING:
            return {"status": plan.status, "error": f"计划非 running（{plan.status}）"}

        # 门联动：确认门开着 → 暂停，不推进
        if gate_is_open is not None and gate_is_open(session):
            plan.status = PAUSED
            session.commit()
            return {"status": PAUSED, "reason": "确认门开着，暂停推进"}

        step = plan.steps[plan.current_step]
        last_error = None
        result = None
        for _ in range(2):  # 初始 + 重试 1 次
            try:
                result = execute_fn(step)
                break
            except Exception as e:  # noqa: BLE001
                last_error = str(e)
        else:
            plan.error = last_error
            session.commit()
            return {"status": "failed", "step": step["step"], "error": last_error, "retried": True}

        plan.error = None
        plan.retry_count = 0
        plan.current_step += 1
        if plan.current_step >= len(plan.steps):
            plan.status = COMPLETED
            plan.completed_at = datetime.utcnow()
        session.commit()
        return {"status": "ok", "step": step["step"], "result": result, "plan_status": plan.status}

    # ---------- 暂停 / 恢复 / 重同步 ----------
    def pause(self, session, plan_id: str) -> dict:
        plan = self.get_plan(session, plan_id)
        if plan is None:
            return {"error": f"计划 {plan_id} 不存在"}
        if plan.status != RUNNING:
            return {"error": f"计划非 running（{plan.status}）"}
        plan.status = PAUSED
        session.commit()
        return {"status": PAUSED}

    def resume(self, session, plan_id: str) -> dict:
        plan = self.get_plan(session, plan_id)
        if plan is None:
            return {"error": f"计划 {plan_id} 不存在"}
        if plan.status != PAUSED:
            return {"error": f"计划非 paused（{plan.status}）"}
        plan.status = RUNNING
        session.commit()
        return {"status": RUNNING}

    def resync(self, session) -> int:
        """重启后重同步：running 计划 → paused（不自动重试，需显式继续）。"""
        running = session.execute(select(PlanRun).where(PlanRun.status == RUNNING)).scalars().all()
        for p in running:
            p.status = PAUSED
        if running:
            session.commit()
        return len(running)
