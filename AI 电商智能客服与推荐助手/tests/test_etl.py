"""数据导入/导出测试：导入 / 幂等 / 逐行报错 / 导出 / 空文件 / 审计 / 异步。"""
from __future__ import annotations

import io
import time
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.etl import (
    export_orders_csv,
    export_orders_excel,
    export_products_csv,
    import_products_csv,
    import_products_csv_async,
    task_manager,
)
from app.enums import OrderStatus, PaymentMethod, LogisticsStatus
from app.models import AuditLog, Base, Category, Order, Product, User


@pytest.fixture
def session_factory(tmp_path):
    db_path = tmp_path / "etl.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False}, future=True)

    @event.listens_for(eng, "connect")
    def _fk(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(eng)
    return sessionmaker(bind=eng, expire_on_commit=False)


@pytest.fixture
def session(session_factory):
    s = session_factory()
    yield s
    s.close()


def _seed_category(session) -> int:
    c = Category(name="数码", slug="electronics")
    session.add(c)
    session.commit()
    return c.id


def _seed_order(session) -> None:
    u = User(username="alice", password_hash="h")
    session.add(u)
    session.commit()
    session.add(Order(
        order_no="o20261212001", user_id=u.id, status=OrderStatus.paid,
        total_amount=Decimal("199.00"), pay_amount=Decimal("199.00"),
        payment_method=PaymentMethod.wechat, logistics_status=LogisticsStatus.in_transit,
        tracking_no="SF123456",
    ))
    session.commit()


# ---------- 导入 ----------

def test_import_valid(session):
    cid = _seed_category(session)
    csv_text = f"sku,name,price,category_id\nP1,耳机,199.00,{cid}\nP2,耳机2,299.00,{cid}\n"
    r = import_products_csv(session, csv_text)
    assert r.ok
    assert r.data["success"] == 2
    assert r.data["created"] == 2
    assert session.execute(select(func.count()).select_from(Product)).scalar_one() == 2


def test_import_idempotent_merge(session):
    cid = _seed_category(session)
    csv_text = f"sku,name,price,category_id\nP1,耳机,199.00,{cid}\n"
    import_products_csv(session, csv_text)
    r2 = import_products_csv(session, csv_text)
    assert r2.data["updated"] == 1  # 第二次为合并更新
    assert session.execute(select(func.count()).select_from(Product)).scalar_one() == 1  # 不重复


def test_import_row_errors(session):
    cid = _seed_category(session)
    csv_text = (
        f"sku,name,price,category_id\n"
        f"P1,好货,199.00,{cid}\n"      # 合法
        f",缺sku,10.00,{cid}\n"         # 缺 sku
        f"P2,格式错,abc,{cid}\n"        # price 格式错
        f"P3,坏类目,50.00,9999\n"       # 类目不存在
    )
    r = import_products_csv(session, csv_text)
    assert r.ok is True  # 不整批失败
    assert r.data["success"] == 1
    assert r.data["failed"] == 3
    error_rows = sorted(e["row"] for e in r.data["errors"])
    assert error_rows == [3, 4, 5]  # 逐行报错
    assert session.execute(select(func.count()).select_from(Product)).scalar_one() == 1


def test_import_empty_file(session):
    r = import_products_csv(session, "")
    assert r.ok is False
    assert "空文件" in r.message
    r2 = import_products_csv(session, "sku,name,price,category_id\n")
    assert r2.ok is False


# ---------- 导出 ----------

def test_export_orders_csv(session):
    _seed_order(session)
    r = export_orders_csv(session)
    assert r.ok
    assert r.data["format"] == "csv"
    assert r.data["count"] == 1
    lines = r.data["content"].strip().splitlines()
    assert lines[0].startswith("order_no")  # 表头
    assert len(lines) == 2  # 表头 + 1 数据行
    assert "o20261212001" in lines[1]


def test_export_orders_excel(session):
    _seed_order(session)
    r = export_orders_excel(session)
    assert r.ok
    assert r.data["format"] == "xlsx"
    assert len(r.data["content"]) > 0
    wb = load_workbook(io.BytesIO(r.data["content"]))
    assert wb.active.max_row == 2  # 表头 + 1 数据行


def test_export_no_data_returns_empty_file(session):
    r = export_orders_csv(session)
    assert r.ok
    assert r.data["count"] == 0
    lines = r.data["content"].strip().splitlines()
    assert len(lines) == 1  # 只有表头


# ---------- 审计 ----------

def test_audit_log_written(session):
    cid = _seed_category(session)
    import_products_csv(session, f"sku,name,price,category_id\nP1,耳机,199,{cid}\n")
    export_orders_csv(session)
    actions = [l.action.value for l in session.execute(select(AuditLog)).scalars().all()]
    assert "import_products" in actions
    assert "export_orders" in actions


# ---------- 异步 ----------

def test_async_import_with_progress(session_factory):
    s = session_factory()
    c = Category(name="数码", slug="elec")
    s.add(c)
    s.commit()
    cid = c.id
    s.close()

    task_id = import_products_csv_async(session_factory, f"sku,name,price,category_id\nP1,耳机,199,{cid}\n")
    deadline = time.time() + 10
    st = None
    while time.time() < deadline:
        st = task_manager.get(task_id)
        if st and st["status"] in ("success", "failed"):
            break
        time.sleep(0.05)
    assert st is not None and st["status"] == "success"
    assert st["progress"] == 100
    assert st["result"].ok

    s = session_factory()
    assert s.execute(select(func.count()).select_from(Product)).scalar_one() == 1
    s.close()
