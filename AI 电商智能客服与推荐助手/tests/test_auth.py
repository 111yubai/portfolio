"""认证授权测试：401 / 403 / 本人数据 / 白名单 / refresh / register / 敏感操作审计。"""
from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.api.main import create_app
from app.api.security import hash_password
from app.db import get_db
from app.enums import LogisticsStatus, OrderStatus, PaymentMethod, ProductStatus, SecurityAction, UserRole
from app.models import Base, Category, Order, Product, SecurityEvent, User


@pytest.fixture
def api(tmp_path):
    db_path = tmp_path / "auth.db"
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
               payment_method=PaymentMethod.wechat, logistics_status=LogisticsStatus.in_transit)
    o2 = Order(order_no="o2", user_id=bob.id, status=OrderStatus.paid,
               total_amount=Decimal("99.00"), pay_amount=Decimal("99.00"),
               payment_method=PaymentMethod.alipay, logistics_status=LogisticsStatus.not_shipped)
    s.add_all([o1, o2])
    s.commit()
    ids = {"alice_id": alice.id, "product_id": p.id, "order_alice": o1.id, "order_bob": o2.id}
    s.close()
    return ids


def _login(client, username, password="secret") -> str:
    r = client.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return r.json()["data"]["access_token"]


# ---------- 无 token → 401 ----------

def test_no_token_401(api):
    client, _ = api
    r = client.get("/products")
    assert r.status_code == 401
    assert r.json()["error_code"] == "UNAUTHORIZED"


# ---------- 无效/伪造 token → 401 ----------

def test_invalid_token_401(api):
    client, _ = api
    r = client.get("/products", headers={"Authorization": "Bearer forged.invalid.token"})
    assert r.status_code == 401
    assert r.json()["error_code"] == "UNAUTHORIZED"


def test_refresh_token_cannot_access(api):
    client, factory = api
    _seed(factory)
    login = client.post("/auth/login", json={"username": "alice", "password": "secret"}).json()["data"]
    refresh_token = login["refresh_token"]
    r = client.get("/products", headers={"Authorization": f"Bearer {refresh_token}"})
    assert r.status_code == 401  # refresh token 不能当 access token 用


# ---------- 越权 → 403（低权限调高权限接口） ----------

def test_forbidden_403(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "alice")  # customer
    r = client.delete(f"/products/{ids['product_id']}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403
    assert r.json()["error_code"] == "FORBIDDEN"


# ---------- 本人数据 → 200 ----------

def test_own_data_200(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "alice")
    r = client.get(f"/orders/{ids['order_alice']}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["code"] == "OK"


def test_others_data_403(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "alice")
    r = client.get(f"/orders/{ids['order_bob']}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403  # 行级收窄，不泄露他人数据


# ---------- 白名单（登录无需 token） ----------

def test_whitelist_login_no_token(api):
    client, factory = api
    _seed(factory)
    r = client.post("/auth/login", json={"username": "alice", "password": "secret"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["access_token"]
    assert data["refresh_token"]


# ---------- refresh / register ----------

def test_refresh_flow(api):
    client, factory = api
    _seed(factory)
    login = client.post("/auth/login", json={"username": "alice", "password": "secret"}).json()["data"]
    r = client.post("/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert r.status_code == 200
    new_access = r.json()["data"]["access_token"]
    # 新 access token 可用
    r2 = client.get("/products", headers={"Authorization": f"Bearer {new_access}"})
    assert r2.status_code == 200


def test_register_then_login(api):
    client, _ = api
    r = client.post("/auth/register", json={"username": "carol", "password": "secret123"})
    assert r.status_code == 200
    r2 = client.post("/auth/login", json={"username": "carol", "password": "secret123"})
    assert r2.status_code == 200


# ---------- 敏感操作审计 ----------

def test_sensitive_operation_audited(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "admin")
    r = client.delete(f"/products/{ids['product_id']}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200

    s = factory()
    actions = [e.action.value for e in s.execute(select(SecurityEvent)).scalars().all()]
    s.close()
    assert SecurityAction.product_delete.value in actions
    assert SecurityAction.login.value in actions  # 登录也审计
