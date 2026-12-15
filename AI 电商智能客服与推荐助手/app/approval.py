"""人工审批/确认门：需审批操作先登记待批，结构化决定后确定性重放。

- 门是数据状态强制（复用 ApprovalGate 实体），无内存态，重启可恢复；
- 决定必须是结构化对象（approve/reject/abandon），禁自然语言审批；
- 决定与门强绑定（gate_id 一一对应），批准门 A 绝不执行门 B；
- 门开着时其余工具调用一律拦截，防止绕过；
- 批准后确定性重放被拦调用，结果幂等（不重复执行）。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from enum import Enum
from uuid import uuid4

from sqlalchemy import select

from .config_loader import load_policies
from .enums import GateActionType, GateStatus
from .models import ApprovalGate
from .tools import registry


class Decision(str, Enum):
    approve = "approve"   # 批准
    reject = "reject"     # 打回
    abandon = "abandon"   # 放弃


# 需审批操作清单：工具名 → action_type（从 configs/policies.json 读）
APPROVAL_REQUIRED: dict = load_policies()["approval_required"]


class ApprovalManager:
    """人工审批门（有状态在 DB，管理器无内存态）。"""

    # ---------- 登记待批 ----------
    def open_gate(self, session, tool_name: str, action_type: str, args: dict, requested_by: int) -> str:
        """需审批工具被调用时先登记待批，不执行。返回 gate_id。"""
        gate = ApprovalGate(
            gate_id=f"gate_{uuid4().hex[:12]}",
            action_type=GateActionType(action_type),
            payload={"tool": tool_name, "args": dict(args or {}), "replayed": False},
            status=GateStatus.pending,
            user_id=requested_by,
            requested_by=requested_by,
            expires_at=datetime.utcnow() + timedelta(minutes=30),
        )
        session.add(gate)
        session.commit()
        return gate.gate_id

    # ---------- 查询 ----------
    def pending_gate_id(self, session) -> str | None:
        """当前打开的（pending）门 ID；无则 None。"""
        gate = session.execute(
            select(ApprovalGate).where(ApprovalGate.status == GateStatus.pending).order_by(ApprovalGate.id)
        ).scalars().first()
        return gate.gate_id if gate else None

    def get_gate(self, session, gate_id):
        return session.execute(
            select(ApprovalGate).where(ApprovalGate.gate_id == gate_id)
        ).scalar_one_or_none()

    # ---------- 结构化决定 ----------
    def decide(self, session, decision: dict) -> dict:
        """结构化决定：{gate_id, decision: approve|reject|abandon, approver: {sub, role}}。"""
        gate_id = decision.get("gate_id")
        value = decision.get("decision")
        approver = decision.get("approver") or {}

        # 禁自然语言：decision 必须是三个结构化值之一
        if value not in (d.value for d in Decision):
            return {"error": f"非法决定：{value!r}，仅支持 approve/reject/abandon"}
        # 缺身份 / 越权 → fail-closed
        if not approver.get("sub") or not approver.get("role"):
            return {"error": "缺少审批人身份，拒绝（fail-closed）"}
        if approver["role"] not in ("agent", "admin"):
            return {"error": f"角色 {approver['role']!r} 无权审批"}

        gate = self.get_gate(session, gate_id)
        if gate is None:
            return {"error": f"门 {gate_id} 不存在"}
        if gate.status != GateStatus.pending:
            return {"gate_id": gate_id, "status": gate.status.value}  # 幂等：已处理

        gate.approved_by = approver["sub"]
        gate.approver_role = approver["role"]
        gate.approval_note = decision.get("note")
        gate.decided_at = datetime.utcnow()
        if value == Decision.approve.value:
            gate.status = GateStatus.approved
        elif value == Decision.reject.value:
            gate.status = GateStatus.rejected
        else:
            gate.status = GateStatus.cancelled
        session.commit()
        return {"gate_id": gate_id, "status": gate.status.value}

    # ---------- 确定性重放 ----------
    def replay(self, session, gate_id) -> dict:
        """批准后确定性重放被拦调用（幂等：已重放返回缓存结果）。"""
        gate = self.get_gate(session, gate_id)
        if gate is None:
            return {"error": f"门 {gate_id} 不存在"}
        if gate.status != GateStatus.approved:
            return {"error": f"门 {gate_id} 未批准（{gate.status.value}）"}
        payload = dict(gate.payload or {})
        if payload.get("replayed"):
            return payload.get("result", {})  # 幂等：不重复执行
        tool_name = payload["tool"]
        args = payload.get("args", {})
        tool = registry.get(tool_name)
        if tool is None:
            return {"error": f"工具 {tool_name} 未注册"}
        result = tool.function(session, **args, user={"sub": gate.requested_by, "role": "agent"})
        payload["replayed"] = True
        payload["result"] = result
        gate.payload = payload
        session.commit()
        return result

    # ---------- 受门保护的工具执行 ----------
    def execute_guarded(self, session, tool_name: str, args: dict, user: dict) -> dict:
        """需审批→登记待批；门开着→拦截其余调用；否则正常执行。"""
        open_gate = self.pending_gate_id(session)
        if open_gate:
            return {"error": f"存在待审批的门 {open_gate}，其余工具调用已拦截"}
        if tool_name in APPROVAL_REQUIRED:
            gate_id = self.open_gate(session, tool_name, APPROVAL_REQUIRED[tool_name], args, user.get("sub"))
            return {"status": "pending_approval", "gate_id": gate_id}
        tool = registry.get(tool_name)
        if tool is None:
            return {"error": f"未知工具：{tool_name}"}
        return tool.function(session, **args, user=user)
