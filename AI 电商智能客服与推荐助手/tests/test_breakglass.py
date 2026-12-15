"""临时提权（break-glass）测试：默认拒绝 / 显式开启放行 / 超时失效 / 审计 / 原因必填。"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.api.main import create_app
from app.api.security import hash_password
from app.db import get_db
from app.enums import ProductStatus, SecurityAction, UserRole
from app.models import Base, Category, Product, SecurityEvent, User
from app.services.breakglass import get_active_breakglass, open_breakglass


@pytest.fixture
def api(tmp_path):
    db_path = tmp_path / "bg.db"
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
    agent = User(username="agent1", password_hash=hash_password("secret"), role=UserRole.agent)
    s.add_all([admin, agent])
    s.commit()
    cat = Category(name="数码", slug="elec")
    s.add(cat)
    s.commit()
    p = Product(sku="P1", name="耳机", price=199, category_id=cat.id,
                stock_quantity=10, status=ProductStatus.on_sale)
    s.add(p)
    s.commit()
    ids = {"agent_id": agent.id, "product_id": p.id}
    s.close()
    return ids


def _login(client, username) -> str:
    r = client.post("/auth/login", json={"username": username, "password": "secret"})
    return r.json()["data"]["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- 默认：未提权越域 → 拒绝 ----------

def test_default_no_breakglass_deny(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "agent1")  # agent 无 product:delete
    r = client.delete(f"/products/{ids['product_id']}", headers=_h(token))
    assert r.status_code == 403
    assert r.json()["error_code"] == "FORBIDDEN"


# ---------- 提权：显式开启 → 放行 ----------

def test_open_breakglass_allows(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "agent1")

    r = client.post("/auth/breakglass", json={"reason": "紧急下架问题商品"}, headers=_h(token))
    assert r.status_code == 200
    assert r.json()["data"]["ttl"] == 300

    r2 = client.delete(f"/products/{ids['product_id']}", headers=_h(token))
    assert r2.status_code == 200


# ---------- 超时：过期后失效 ----------

def test_timeout_expires(api):
    client, factory = api
    ids = _seed(factory)
    s = factory()
    open_breakglass(s, ids["agent_id"], "紧急处理", ttl=1)
    assert get_active_breakglass(s, ids["agent_id"]) is not None
    # 过期后失效
    assert get_active_breakglass(s, ids["agent_id"], now=datetime.utcnow() + timedelta(seconds=60)) is None
    s.close()


# ---------- 审计：提权操作有记录 ----------

def test_audit_records(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "agent1")
    client.post("/auth/breakglass", json={"reason": "紧急处理"}, headers=_h(token))
    client.delete(f"/products/{ids['product_id']}", headers=_h(token))

    s = factory()
    actions = [e.action.value for e in s.execute(select(SecurityEvent)).scalars().all()]
    s.close()
    assert SecurityAction.break_glass_open.value in actions
    assert SecurityAction.break_glass_use.value in actions


# ---------- 原因必填 ----------

def test_reason_required(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "agent1")
    # 空原因 → 422（Pydantic 校验）
    r = client.post("/auth/breakglass", json={"reason": ""}, headers=_h(token))
    assert r.status_code == 422


def test_reason_whitespace_rejected(api):
    client, factory = api
    ids = _seed(factory)
    s = factory()
    # 纯空白原因 → service 拒绝
    r = open_breakglass(s, ids["agent_id"], "   ")
    s.close()
    assert r.ok is False
    assert "原因" in r.message
