"""CRUD 层测试：插入 / 唯一冲突 / 外键 / 校验 / 幂等 / 回滚。"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy.exc import IntegrityError

from app import crud
from app.enums import TicketType, UserRole
from app.models import Category, Product, Ticket, User
from app.result import ALREADY_EXISTS, FOREIGN_KEY_VIOLATION, VALIDATION_ERROR


def test_insert_valid(session):
    r = crud.create(session, User, username="alice", password_hash="h")
    assert r.ok is True
    assert r.data.id is not None
    assert r.data.role == UserRole.customer  # server_default 生效
    session.commit()
    r2 = crud.get(session, User, r.data.id)
    assert r2.ok is True
    assert r2.data.username == "alice"


def test_unique_conflict_returns_exists(session):
    crud.create(session, User, username="alice", password_hash="h")
    session.commit()
    r = crud.create(session, User, username="alice", password_hash="h")
    assert r.ok is False
    assert r.error_code == ALREADY_EXISTS


def test_foreign_key_violation(session):
    r = crud.create(session, Product, category_id=999999, name="x", price=Decimal("10.00"), sku="SKU999")
    assert r.ok is False
    assert r.error_code == FOREIGN_KEY_VIOLATION


def test_null_required_field_blocked(session):
    r = crud.create(session, User)
    assert r.ok is False
    assert r.error_code == VALIDATION_ERROR


def test_invalid_enum_blocked(session):
    r = crud.create(session, User, username="x", password_hash="h", role="superadmin")
    assert r.ok is False
    assert r.error_code == VALIDATION_ERROR


def test_ticket_idempotent(session):
    u = crud.create(session, User, username="a", password_hash="h").data
    session.commit()
    r1 = crud.create_ticket_idempotent(session, ticket_id="t1", user_id=u.id, type=TicketType.refund)
    session.commit()
    r2 = crud.create_ticket_idempotent(session, ticket_id="t1", user_id=u.id, type=TicketType.refund)
    assert r1.ok and r2.ok
    assert r1.data.id == r2.data.id  # 幂等：返回同一工单
    session.commit()
    assert session.query(Ticket).filter_by(ticket_id="t1").count() == 1


def test_rollback_no_partial_data(session):
    # 准备已提交的 category
    cat = Category(name="c", slug="c1")
    session.add(cat)
    session.commit()

    # 事务内：先写一条合法，再写一条外键非法 → 整体回滚，合法那条也不能残留
    try:
        session.begin()
        p1 = Product(name="p", category_id=cat.id, price=Decimal("10.00"), sku="S1")
        session.add(p1)
        session.flush()
        p2 = Product(name="p2", category_id=999999, price=Decimal("10.00"), sku="S2")
        session.add(p2)
        session.flush()  # 触发外键错误
        assert False, "应当抛出 IntegrityError"
    except IntegrityError:
        session.rollback()

    assert session.query(Product).filter_by(sku="S1").count() == 0
