"""REST API 测试：统一响应 / 422 / 500 兜底 / 空列表 / 401 / 403 / 404 / 行级越权 / 429 / 敏感字段。"""
from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.main import create_app
from app.api.security import hash_password
from app.db import get_db
from app.enums import LogisticsStatus, OrderStatus, PaymentMethod, ProductStatus, UserRole
from app.models import Base, Category, Order, Product, User


@pytest.fixture
def api(tmp_path):
    db_path = tmp_path / "api.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False}, future=True)

    @event.listens_for(eng, "connect")
    def _fk(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(eng)
    factory = sessionmaker(bind=eng, expire_on_commit=False)

    app = create_app()

    def override_get_db():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app, raise_server_exceptions=False)
    yield client, factory
    client.close()
    eng.dispose()


def _seed(factory) -> dict:
    s = factory()
    admin = User(username="admin", password_hash=hash_password("secret"), role=UserRole.admin)
    alice = User(username="alice", password_hash=hash_password("secret"), role=UserRole.customer)
    bob = User(username="bob", password_hash=hash_password("secret"), role=UserRole.customer)
    s.add_all([admin, alice, bob])
    s.commit()
    cat = Category(name="数码", slug="elec")
    s.add(cat)
    s.commit()
    p = Product(sku="P1", name="耳机", price=Decimal("199.00"), category_id=cat.id,
                stock_quantity=10, status=ProductStatus.on_sale)
    s.add(p)
    s.commit()
    o1 = Order(order_no="o1", user_id=alice.id, status=OrderStatus.paid,
               total_amount=Decimal("199.00"), pay_amount=Decimal("199.00"),
               payment_method=PaymentMethod.wechat, logistics_status=LogisticsStatus.in_transit,
               tracking_no="SF1")
    o2 = Order(order_no="o2", user_id=bob.id, status=OrderStatus.paid,
               total_amount=Decimal("99.00"), pay_amount=Decimal("99.00"),
               payment_method=PaymentMethod.alipay, logistics_status=LogisticsStatus.not_shipped)
    s.add_all([o1, o2])
    s.commit()
    ids = {"admin_id": admin.id, "alice_id": alice.id, "bob_id": bob.id,
           "product_id": p.id, "order_alice": o1.id, "order_bob": o2.id}
    s.close()
    return ids


def _login(client, username="admin", password="secret") -> str:
    r = client.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return r.json()["data"]["access_token"]


# ---------- 成功 / 统一结构 ----------

def test_success_unified_structure(api):
    client, _ = api
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == "OK"
    assert "data" in body and "message" in body


# ---------- 校验失败 422 字段级错误 ----------

def test_validation_422_field_errors(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "admin", "secret")
    r = client.post("/products", json={"sku": "", "name": "", "price": -5, "category_id": 0},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 422
    body = r.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    fields = {e["field"] for e in body["detail"]}
    assert "price" in fields
    assert "name" in fields


# ---------- 异常 500 兜底（不泄露堆栈） ----------

def test_exception_500_fallback(api):
    client, _ = api
    r = client.get("/_boom")
    assert r.status_code == 500
    body = r.json()
    assert body["error_code"] == "INTERNAL_ERROR"
    assert "RuntimeError" not in r.text
    assert "Traceback" not in r.text


# ---------- 空数据 200 空列表 ----------

def test_empty_list_200(api):
    client, _ = api
    client.post("/auth/register", json={"username": "newuser", "password": "secret123"})
    token = _login(client, "newuser", "secret123")
    r = client.get("/products", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["data"]["items"] == []
    assert r.json()["data"]["total"] == 0


# ---------- 401 缺 token ----------

def test_401_missing_token(api):
    client, _ = api
    r = client.get("/orders")
    assert r.status_code == 401
    assert r.json()["error_code"] == "UNAUTHORIZED"


# ---------- 403 越权（customer 调 admin 端点） ----------

def test_403_forbidden(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "alice", "secret")
    r = client.delete("/products/1", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403
    assert r.json()["error_code"] == "FORBIDDEN"


# ---------- 404 不存在 ----------

def test_404_not_found(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "alice", "secret")
    r = client.get("/products/9999", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404
    assert r.json()["error_code"] == "NOT_FOUND"


# ---------- 行级越权 403（访问他人订单不泄露） ----------

def test_row_level_403(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "alice", "secret")
    r = client.get(f"/orders/{ids['order_bob']}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403
    assert r.json()["error_code"] == "FORBIDDEN"
    # 本人订单可访问
    r2 = client.get(f"/orders/{ids['order_alice']}", headers={"Authorization": f"Bearer {token}"})
    assert r2.status_code == 200


# ---------- 429 限流 ----------

def test_429_rate_limit(api):
    client, _ = api
    assert client.get("/limited").status_code == 200
    assert client.get("/limited").status_code == 200
    r = client.get("/limited")
    assert r.status_code == 429
    assert r.json()["error_code"] == "RATE_LIMITED"


# ---------- 敏感字段不泄露 ----------

def test_no_sensitive_field_leak(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "alice", "secret")
    r = client.get("/orders", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert "password_hash" not in r.text
    assert "payment_txn_id" not in r.text
