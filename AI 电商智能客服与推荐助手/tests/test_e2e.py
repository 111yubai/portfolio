"""端到端冒烟测试：健康/监控 → 注册登录 → 商品 → 推荐 → 售后问答 → 退款审批全链路。"""
from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.main import create_app
from app.api.security import hash_password
from app.db import get_db
from app.enums import LogisticsStatus, OrderStatus, PaymentMethod, UserRole
from app.models import Base, Category, Order, User


@pytest.fixture
def api(tmp_path):
    db_path = tmp_path / "e2e.db"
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


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_cors_headers(api):
    """前端开发服务器（localhost:5173）跨域访问应放行。"""
    client, _ = api
    r = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def _login(client, username):
    r = client.post("/auth/login", json={"username": username, "password": "secret"})
    assert r.status_code == 200
    return r.json()["data"]["access_token"]


def test_full_journey(api):
    client, factory = api

    # ---------- 1) 健康检查 + 监控端点 ----------
    assert client.get("/health").json()["code"] == "OK"
    assert client.get("/health/ready").json()["data"]["status"] == "ready"
    metrics_text = client.get("/metrics").text
    assert "llm_calls_total" in metrics_text and "llm_total_cost" in metrics_text

    # ---------- 2) 造 admin + agent（register 只造 customer）----------
    s = factory()
    admin = User(username="admin", password_hash=hash_password("secret"), role=UserRole.admin)
    agent = User(username="agent", password_hash=hash_password("secret"), role=UserRole.agent)
    cat = Category(name="数码", slug="elec")
    s.add_all([admin, agent, cat])
    s.commit()
    admin_tok = _login(client, "admin")
    agent_tok = _login(client, "agent")

    # ---------- 3) 注册 + 登录 customer ----------
    r = client.post("/auth/register", json={"username": "alice", "password": "secret", "email": "a@x.com"})
    assert r.status_code == 200
    alice_id = r.json()["data"]["id"]
    alice_tok = _login(client, "alice")

    # ---------- 4) 管理员创建商品 → 客户查看 + 推荐 ----------
    r = client.post("/products", json={"sku": "SKU-1", "name": "蓝牙耳机", "price": "199.00",
                                       "category_id": cat.id, "stock_quantity": 10},
                    headers=_h(admin_tok))
    assert r.status_code == 200

    r = client.get("/products", headers=_h(alice_tok))
    assert r.json()["data"]["total"] == 1

    r = client.post("/recommend", json={"query": "耳机", "top_k": 5}, headers=_h(alice_tok))
    assert r.status_code == 200
    assert "event: recommend" in r.text

    # ---------- 5) 售后问答（SSE，无 LLM key → 关键词兜底）----------
    r = client.post("/chat", json={"message": "怎么退款"}, headers=_h(alice_tok))
    assert r.status_code == 200
    assert "event: delta" in r.text

    # ---------- 6) 退款工单 → 客服审批 → 订单取消 ----------
    order = Order(order_no="o-e2e-1", user_id=alice_id, status=OrderStatus.paid,
                  total_amount=Decimal("199.00"), pay_amount=Decimal("199.00"),
                  payment_method=PaymentMethod.wechat, logistics_status=LogisticsStatus.not_shipped)
    s.add(order)
    s.commit()

    r = client.post("/tickets/refund", json={"order_id": order.id, "reason": "不想要了"}, headers=_h(alice_tok))
    assert r.status_code == 200
    ticket_id = r.json()["data"]["ticket_id"]

    r = client.post(f"/tickets/{ticket_id}/approve", json={}, headers=_h(agent_tok))
    assert r.status_code == 200
    assert r.json()["data"]["gate_status"] == "approved"

    s.refresh(order)
    assert order.status == OrderStatus.cancelled  # 退款完成
    s.close()
