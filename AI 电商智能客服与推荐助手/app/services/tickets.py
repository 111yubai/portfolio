"""退换货工单 + 退款审批门业务逻辑。

退款流程（状态机）：
- create_refund_ticket：订单 status∈{paid,shipped,delivered} → 记 pre_refund_status、置 refunding，建工单 + 审批门(pending)
- decide_refund(approve)：审批门 approved，订单 → cancelled（退款完成，终态）
- decide_refund(reject)：审批门 rejected，订单 → pre_refund_status（恢复）
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..enums import GateActionType, GateStatus, OrderStatus, TicketStatus, TicketType
from ..models import ApprovalGate, Order, Ticket
from ..result import NOT_FOUND, VALIDATION_ERROR, Result
from ..state_machine import OrderStateMachine

REFUNDABLE_STATUSES = {OrderStatus.paid, OrderStatus.shipped, OrderStatus.delivered}
OPEN_TICKET_STATUSES = {TicketStatus.open, TicketStatus.processing, TicketStatus.waiting_customer}

_sm = OrderStateMachine()


def create_refund_ticket(
    session: Session,
    user_id: int,
    order_id: int,
    reason: str,
    refund_amount: Optional[float] = None,
) -> Result:
    order = session.get(Order, order_id)
    if order is None:
        return Result.failure(NOT_FOUND, f"订单 {order_id} 不存在")
    if order.user_id != user_id:
        return Result.failure("FORBIDDEN", "越权：无权为该订单退款")

    # 幂等（先于状态校验）：同订单已有未关闭退款工单 → 返回已有工单，不重复创建
    existing = session.execute(
        select(Ticket).where(
            Ticket.order_id == order_id,
            Ticket.type == TicketType.refund,
            Ticket.status.in_(OPEN_TICKET_STATUSES),
        )
    ).scalars().first()
    if existing is not None:
        return Result.success({"ticket_id": existing.ticket_id, "gate_status": GateStatus.pending.value, "created": False})

    if order.status not in REFUNDABLE_STATUSES:
        return Result.failure(VALIDATION_ERROR, f"订单状态 {order.status.value} 不可退款")

    # 状态机流转：paid/shipped/delivered → refunding（含 7 天退款窗口守卫 + 乐观锁 + 快照）
    r = _sm.transition(session, order, "refunding")
    if "error" in r:
        return Result.failure(VALIDATION_ERROR, r["error"])

    ticket = Ticket(
        ticket_id=f"ticket_{uuid4().hex[:12]}", user_id=user_id, order_id=order_id,
        type=TicketType.refund, status=TicketStatus.open, reason=reason,
        refund_amount=refund_amount if refund_amount is not None else float(order.pay_amount),
    )
    session.add(ticket)
    session.flush()
    gate = ApprovalGate(
        gate_id=f"gate_{uuid4().hex[:12]}", ticket_id=ticket.ticket_id, order_id=order_id,
        user_id=user_id, action_type=GateActionType.refund,
        payload={"order_no": order.order_no, "refund_amount": float(order.pay_amount)},
        status=GateStatus.pending, requested_by=user_id,
        expires_at=datetime.utcnow() + timedelta(minutes=30),
    )
    session.add(gate)
    return Result.success({"ticket_id": ticket.ticket_id, "gate_status": gate.status.value, "created": True})


def decide_refund(session: Session, ticket_id: str, decision: str, approver: dict) -> Result:
    """审批退款：decision ∈ {approve, reject}。"""
    if decision not in ("approve", "reject"):
        return Result.failure(VALIDATION_ERROR, f"非法决定：{decision}")
    ticket = session.execute(select(Ticket).where(Ticket.ticket_id == ticket_id)).scalar_one_or_none()
    if ticket is None:
        return Result.failure(NOT_FOUND, f"工单 {ticket_id} 不存在")
    gate = session.execute(
        select(ApprovalGate).where(
            ApprovalGate.ticket_id == ticket_id, ApprovalGate.status == GateStatus.pending
        )
    ).scalars().first()
    if gate is None:
        return Result.failure(VALIDATION_ERROR, "无待审批的退款审批门")

    gate.approved_by = approver["sub"]
    gate.approver_role = approver["role"]
    gate.decided_at = datetime.utcnow()
    order = session.get(Order, ticket.order_id) if ticket.order_id else None

    if decision == "approve":
        gate.status = GateStatus.approved
        ticket.status = TicketStatus.resolved
        if order is not None:
            r = _sm.transition(session, order, "cancelled")  # refunding → cancelled（退款完成）
            if "error" in r:
                return Result.failure(VALIDATION_ERROR, r["error"])
    else:
        gate.status = GateStatus.rejected
        ticket.status = TicketStatus.rejected
        if order is not None and order.pre_refund_status is not None:
            r = _sm.restore_from_refund(session, order)  # 打回恢复
            if "error" in r:
                return Result.failure(VALIDATION_ERROR, r["error"])
    return Result.success({"gate_status": gate.status.value})


def abandon_refund(session: Session, ticket_id: str, approver: dict) -> Result:
    """放弃退款审批：审批门 cancelled，订单恢复 pre_refund_status，工单 closed。"""
    ticket = session.execute(select(Ticket).where(Ticket.ticket_id == ticket_id)).scalar_one_or_none()
    if ticket is None:
        return Result.failure(NOT_FOUND, f"工单 {ticket_id} 不存在")
    gate = session.execute(
        select(ApprovalGate).where(
            ApprovalGate.ticket_id == ticket_id, ApprovalGate.status == GateStatus.pending
        )
    ).scalars().first()
    if gate is None:
        return Result.failure(VALIDATION_ERROR, "无待审批的退款审批门")

    gate.status = GateStatus.cancelled
    gate.approved_by = approver["sub"]
    gate.approver_role = approver["role"]
    gate.decided_at = datetime.utcnow()
    order = session.get(Order, ticket.order_id) if ticket.order_id else None
    ticket.status = TicketStatus.closed
    if order is not None and order.pre_refund_status is not None:
        r = _sm.restore_from_refund(session, order)  # 放弃 → 恢复原状态
        if "error" in r:
            return Result.failure(VALIDATION_ERROR, r["error"])
    return Result.success({"gate_status": gate.status.value})
