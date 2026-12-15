"""工具目录真实实现测试：6 个工具不再是桩。"""
from __future__ import annotations

from decimal import Decimal

from app.enums import LogisticsStatus, OrderStatus, PaymentMethod, ProductStatus, UserRole
from app.models import Category, Order, Product, User
from app.tools import dispatch


def _seed_category(session) -> int:
    cat = Category(name="数码", slug="elec")
    session.add(cat)
    session.commit()
    return cat.id


def _seed_product(session, cat_id, sku="P1", name="蓝牙耳机"):
    p = Product(sku=sku, name=name, price=Decimal("199.00"), category_id=cat_id,
                stock_quantity=10, status=ProductStatus.on_sale)
    session.add(p)
    session.commit()
    return p.id


def test_recommend_product_real(session):
    cat = _seed_category(session)
    _seed_product(session, cat)
    r = dispatch("recommend_product", session, {"role": "customer", "sub": 1}, {"query": "蓝牙"})
    assert "error" not in r
    assert any(x["name"] == "蓝牙耳机" for x in r["items"])


def test_chat_tool_real(session):
    r = dispatch("chat", session, {"role": "customer", "sub": 1}, {"message": "怎么退款"})
    assert "answer" in r and "退款" in r["answer"]  # 无 LLM key → 关键词兜底


def test_handle_ticket_real(session):
    r = dispatch("handle_ticket", session, {"role": "agent", "sub": 2}, {"action": "list"})
    assert r["status"] == "ok" and "tickets" in r
    r2 = dispatch("handle_ticket", session, {"role": "agent", "sub": 2}, {"action": "bad"})
    assert "error" in r2


def test_manage_product_real(session):
    cat = _seed_category(session)
    r = dispatch("manage_product", session, {"role": "admin", "sub": 3},
                 {"action": "create", "sku": "P9", "name": "数据线", "price": "9.90", "category_id": cat})
    assert r["status"] == "ok"


def test_manage_knowledge_real(session):
    r = dispatch("manage_knowledge", session, {"role": "admin", "sub": 3},
                 {"action": "add", "source_id": "faq_1", "type": "faq", "title": "退货政策", "collection": "faq"})
    assert r["status"] == "ok"
    r2 = dispatch("manage_knowledge", session, {"role": "admin", "sub": 3}, {"action": "list"})
    assert any(s["source_id"] == "faq_1" for s in r2["sources"])


def test_approve_refund_real(session):
    from app.services import create_refund_ticket

    cat = _seed_category(session)
    _seed_product(session, cat)
    u = User(username="alice", password_hash="x", role=UserRole.customer)
    agent = User(username="bob", password_hash="x", role=UserRole.agent)
    session.add_all([u, agent])
    session.commit()

    order = Order(order_no="o12345678", user_id=u.id, status=OrderStatus.paid,
                  total_amount=Decimal("199.00"), pay_amount=Decimal("199.00"),
                  payment_method=PaymentMethod.wechat, logistics_status=LogisticsStatus.not_shipped)
    session.add(order)
    session.commit()

    res = create_refund_ticket(session, u.id, order.id, "不想要了")
    session.commit()
    ticket_id = res.data["ticket_id"]

    r = dispatch("approve_refund", session, {"role": "agent", "sub": agent.id},
                 {"ticket_id": ticket_id, "decision": "approve"})
    assert r["gate_status"] == "approved"
    session.refresh(order)
    assert order.status == OrderStatus.cancelled  # 退款完成
