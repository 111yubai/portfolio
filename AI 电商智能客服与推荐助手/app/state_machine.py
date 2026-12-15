"""订单状态机：合法转移表 + 流转校验 + 时间戳审计 + 乐观锁。

状态：pending / paid / shipped / delivered / refunding / cancelled / completed。
- 主流程：下单→支付→发货→签收→完成；
- 退款：paid/shipped/delivered → refunding → cancelled（delivered 后 7 天内可发起 refunding）；
- cancelled/completed 为终态，不可再流转；
- 支持取消（cancelled）从非终态进入；
- 每次流转记时间戳（*_at 字段），可审计。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import update

from .enums import OrderStatus, PreRefundStatus

ORDER_STATES = ("pending", "paid", "shipped", "delivered", "refunding", "cancelled", "completed")
TERMINAL_STATES = ("cancelled", "completed")
REFUND_WINDOW_DAYS = 7

# 合法转移表（显式声明）：当前态 → 允许的目标态集合
TRANSITIONS = {
    "pending": {"paid", "cancelled"},
    "paid": {"shipped", "refunding", "cancelled"},
    "shipped": {"delivered", "refunding", "cancelled"},
    "delivered": {"completed", "refunding", "cancelled"},
    "refunding": {"cancelled"},
    "cancelled": set(),   # 终态
    "completed": set(),   # 终态
}

# 状态 → 时间戳字段
TIMESTAMP_FIELDS = {
    "paid": "paid_at",
    "shipped": "shipped_at",
    "delivered": "delivered_at",
    "completed": "completed_at",
    "cancelled": "cancelled_at",
}


def legal_transitions() -> list:
    """自动生成合法转移对列表（从 TRANSITIONS 显式表派生）。"""
    return [(f, t) for f, targets in TRANSITIONS.items() for t in sorted(targets)]


def _state_value(status) -> str:
    return status.value if hasattr(status, "value") else str(status)


def _guard_refund_window(order, now: datetime) -> bool:
    """守卫：delivered 后 7 天内可发起 refunding。"""
    delivered_at = getattr(order, "delivered_at", None)
    if delivered_at is None:
        return True
    return (now - delivered_at) <= timedelta(days=REFUND_WINDOW_DAYS)


# 守卫条件（转移 → 额外校验）
GUARDS = {
    ("delivered", "refunding"): _guard_refund_window,
}


class OrderStateMachine:
    """订单状态机。"""

    def can_transition(self, order, target: str):
        """校验当前状态 → 目标状态是否合法，返回 (ok, error)。"""
        current = _state_value(order.status)
        if target not in ORDER_STATES:
            return False, f"未知状态：{target}"
        if current not in ORDER_STATES:
            return False, f"未知当前状态：{current}"
        if current in TERMINAL_STATES:
            return False, f"终态 {current} 不可再流转"
        if target not in TRANSITIONS.get(current, set()):
            return False, f"非法流转：{current} → {target}"
        guard = GUARDS.get((current, target))
        if guard is not None and not guard(order, datetime.utcnow()):
            return False, f"守卫条件不满足：{current} → {target}（退款需在签收后 {REFUND_WINDOW_DAYS} 天内）"
        return True, None

    def transition(self, session, order, target: str) -> dict:
        """执行流转：校验 → 乐观锁条件更新 → 记录时间戳。"""
        ok, err = self.can_transition(order, target)
        if not ok:
            return {"error": err}

        current = _state_value(order.status)
        now = datetime.utcnow()
        values = {"status": OrderStatus(target)}
        ts_field = TIMESTAMP_FIELDS.get(target)
        if ts_field:
            values[ts_field] = now
        if target == "refunding":
            values["pre_refund_status"] = PreRefundStatus(current)  # 退款前状态快照

        # 乐观锁：仅当状态仍是 current 时才更新（防并发脏写）
        result = session.execute(
            update(type(order))
            .where(type(order).id == order.id, type(order).status == order.status)
            .values(**values)
        )
        if result.rowcount == 0:
            session.rollback()
            return {"error": "并发冲突：订单状态已变更，请重试"}
        session.commit()
        session.refresh(order)
        return {"ok": True, "from": current, "to": target, "at": now.isoformat()}

    def restore_from_refund(self, session, order) -> dict:
        """退款打回恢复：refunding → pre_refund_status（paid/shipped/delivered）。

        与 transition 同样的乐观锁；恢复后清空 pre_refund_status 快照。
        """
        current = _state_value(order.status)
        if current != "refunding":
            return {"error": f"非退款中状态 {current}，无法恢复"}
        pre = getattr(order, "pre_refund_status", None)
        if pre is None:
            return {"error": "缺少 pre_refund_status，无法恢复"}
        target = _state_value(pre)
        if target not in ("paid", "shipped", "delivered"):
            return {"error": f"非法恢复目标：{target}"}

        result = session.execute(
            update(type(order))
            .where(type(order).id == order.id, type(order).status == order.status)
            .values(status=OrderStatus(target), pre_refund_status=None)
        )
        if result.rowcount == 0:
            session.rollback()
            return {"error": "并发冲突：订单状态已变更，请重试"}
        session.commit()
        session.refresh(order)
        return {"ok": True, "restored_to": target}
