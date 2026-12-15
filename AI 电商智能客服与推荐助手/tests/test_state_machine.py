"""订单状态机测试：合法 / 非法 / 终态 / 取消 / 守卫 / 并发。"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import update

from app.enums import LogisticsStatus, OrderStatus, PaymentMethod, UserRole
from app.models import Order, User
from app.state_machine import OrderStateMachine, legal_transitions


def _seed_order(session, status):
    u = User(username="alice", password_hash="x", role=UserRole.customer)
    session.add(u)
    session.commit()
    order = Order(order_no="o12345678", user_id=u.id, status=OrderStatus(status),
                  total_amount=Decimal("199.00"), pay_amount=Decimal("199.00"),
                  payment_method=PaymentMethod.wechat, logistics_status=LogisticsStatus.not_shipped)
    session.add(order)
    session.commit()
    return order


# ---------- 合法流转 ----------

def test_legal_transition_paid_to_shipped(session):
    order = _seed_order(session, "paid")
    sm = OrderStateMachine()
    r = sm.transition(session, order, "shipped")
    assert r["ok"] is True
    assert r["from"] == "paid" and r["to"] == "shipped"
    assert order.status == OrderStatus.shipped
    assert order.shipped_at is not None  # 记时间戳


# ---------- 非法流转 ----------

def test_illegal_transition_pending_to_delivered(session):
    order = _seed_order(session, "pending")
    sm = OrderStateMachine()
    r = sm.transition(session, order, "delivered")
    assert "error" in r and "非法流转" in r["error"]


def test_unknown_state(session):
    order = _seed_order(session, "paid")
    sm = OrderStateMachine()
    r = sm.transition(session, order, "unknown")
    assert "error" in r and "未知状态" in r["error"]


# ---------- 终态不可再流转 ----------

def test_terminal_completed_to_refunding(session):
    order = _seed_order(session, "completed")
    sm = OrderStateMachine()
    r = sm.transition(session, order, "refunding")
    assert "error" in r and "终态" in r["error"]


# ---------- 取消：非终态可进入 cancelled ----------

def test_cancel_shipped_to_cancelled(session):
    order = _seed_order(session, "shipped")
    sm = OrderStateMachine()
    r = sm.transition(session, order, "cancelled")
    assert r["ok"] is True
    assert order.status == OrderStatus.cancelled
    assert order.cancelled_at is not None  # 记时间戳


# ---------- 守卫：delivered 后 7 天内可退款 ----------

def test_refund_window_guard(session):
    order = _seed_order(session, "delivered")
    order.delivered_at = datetime.utcnow()
    session.commit()
    sm = OrderStateMachine()
    assert sm.can_transition(order, "refunding")[0] is True  # 7 天内

    order.delivered_at = datetime.utcnow() - timedelta(days=8)
    session.commit()
    ok, err = sm.can_transition(order, "refunding")
    assert ok is False and "守卫" in err  # 超 7 天


# ---------- 并发流转：乐观锁防脏写 ----------

def test_concurrent_conflict(session):
    from sqlalchemy.orm import sessionmaker

    order = _seed_order(session, "paid")
    sm = OrderStateMachine()
    # 另一会话（模拟并发线程）把状态改为 shipped，当前会话 order 仍是 paid（未同步）
    other = sessionmaker(bind=session.get_bind(), expire_on_commit=False)()
    other.execute(update(Order).where(Order.id == order.id).values(status=OrderStatus.shipped))
    other.commit()
    other.close()
    r = sm.transition(session, order, "refunding")
    assert "error" in r and "冲突" in r["error"]


# ---------- 合法转移表 ----------

def test_legal_transitions_table():
    pairs = set(legal_transitions())
    assert ("paid", "shipped") in pairs
    assert ("shipped", "delivered") in pairs
    assert ("delivered", "completed") in pairs
    assert ("shipped", "cancelled") in pairs
    assert ("pending", "delivered") not in pairs
    assert ("completed", "refunding") not in pairs
