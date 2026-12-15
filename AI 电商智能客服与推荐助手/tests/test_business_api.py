"""业务 API 端点测试：成功/校验/鉴权/越权/空数据/异常 + 退款审批门/异步评价分析/SSE/CRUD。"""
from __future__ import annotations

import time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.api.main import create_app
from app.api.security import hash_password
from app.db import get_db
from app.enums import LogisticsStatus, OrderStatus, PaymentMethod, ProductStatus, UserRole
from app.models import Base, Category, Order, Product, Review, User


@pytest.fixture
def api(tmp_path):
    db_path = tmp_path / "biz.db"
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
    s.add_all([admin, alice])
    s.commit()
    cat = Category(name="数码", slug="elec")
    s.add(cat)
    s.commit()
    p = Product(sku="P1", name="蓝牙耳机", price=Decimal("199.00"), category_id=cat.id,
                stock_quantity=10, status=ProductStatus.on_sale, sales_count=100)
    s.add(p)
    s.commit()
    order = Order(order_no="o1", user_id=alice.id, status=OrderStatus.paid,
                  total_amount=Decimal("199.00"), pay_amount=Decimal("199.00"),
                  payment_method=PaymentMethod.wechat, logistics_status=LogisticsStatus.not_shipped)
    s.add(order)
    s.commit()
    ids = {"admin_id": admin.id, "alice_id": alice.id, "product_id": p.id, "order_id": order.id}
    s.close()
    return ids


def _login(client, username="admin", password="secret") -> str:
    r = client.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return r.json()["data"]["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- 6 类核心用例 ----------

def test_success_envelope(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "alice")
    r = client.get("/products", headers=_h(token))
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == "OK" and "data" in body
    assert body["data"]["total"] == 1


def test_missing_field_422(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "alice")
    r = client.post("/reviews", json={"rating": 5}, headers=_h(token))  # 缺 product_id
    assert r.status_code == 422
    assert r.json()["error_code"] == "VALIDATION_ERROR"
    assert any(e["field"] == "product_id" for e in r.json()["detail"])


def test_no_token_401(api):
    client, _ = api
    assert client.get("/products").status_code == 401


def test_forbidden_403(api):
    client, factory = api
    ids = _seed(factory)
    token = _login(client, "alice")  # customer
    r = client.delete(f"/products/{ids['product_id']}", headers=_h(token))
    assert r.status_code == 403


def test_empty_list_200(api):
    client, _ = api
    client.post("/auth/register", json={"username": "carol", "password": "secret123"})
    token = _login(client, "carol", "secret123")
    r = client.get("/orders", headers=_h(token))
    assert r.status_code == 200
    assert r.json()["data"]["items"] == []


def test_exception_500(api):
    client, _ = api
    r = client.get("/_boom")
    assert r.status_code == 500
    assert r.json()["error_code"] == "INTERNAL_ERROR"


# ---------- 退款审批门 ----------

def test_refund_flow_approve(api):
    client, factory = api
    ids = _seed(factory)
    alice = _login(client, "alice")
    admin = _login(client, "admin")

    r = client.post("/tickets/refund", json={"order_id": ids["order_id"], "reason": "不想要了"}, headers=_h(alice))
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["gate_status"] == "pending"
    ticket_id = data["ticket_id"]

    # 订单进入 refunding
    s = factory()
    assert s.get(Order, ids["order_id"]).status == OrderStatus.refunding
    s.close()

    # 幂等：再次发起返回同一工单
    r2 = client.post("/tickets/refund", json={"order_id": ids["order_id"], "reason": "再次"}, headers=_h(alice))
    assert r2.json()["data"]["ticket_id"] == ticket_id

    # 审批通过 → 订单 cancelled
    r3 = client.post(f"/tickets/{ticket_id}/approve", json={}, headers=_h(admin))
    assert r3.status_code == 200
    assert r3.json()["data"]["gate_status"] == "approved"
    s = factory()
    assert s.get(Order, ids["order_id"]).status == OrderStatus.cancelled
    s.close()


def test_refund_reject_restores_order(api):
    client, factory = api
    ids = _seed(factory)
    alice = _login(client, "alice")
    admin = _login(client, "admin")

    ticket_id = client.post("/tickets/refund", json={"order_id": ids["order_id"], "reason": "x"},
                            headers=_h(alice)).json()["data"]["ticket_id"]
    r = client.post(f"/tickets/{ticket_id}/reject", json={}, headers=_h(admin))
    assert r.status_code == 200
    assert r.json()["data"]["gate_status"] == "rejected"
    s = factory()
    assert s.get(Order, ids["order_id"]).status == OrderStatus.paid  # 恢复
    s.close()


# ---------- 异步评价分析 ----------

def test_review_analyze_async(api):
    client, factory = api
    ids = _seed(factory)
    s = factory()
    s.add(Review(product_id=ids["product_id"], user_id=ids["alice_id"], rating=3, content="物流很快，质量好"))
    s.commit()
    s.close()

    admin = _login(client, "admin")
    r = client.post("/reviews/analyze", json={"product_id": ids["product_id"]}, headers=_h(admin))
    assert r.status_code == 200
    task_id = r.json()["data"]["task_id"]

    deadline = time.time() + 10
    st = None
    while time.time() < deadline:
        r = client.get(f"/tasks/{task_id}", headers=_h(admin))
        st = r.json()["data"]
        if st["status"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert st["status"] == "done"
    assert st["result"]["analyzed"] == 1

    s = factory()
    review = s.execute(select(Review)).scalars().first()
    s.close()
    assert review.sentiment is not None
    assert review.aspects_json is not None


# ---------- SSE ----------

def test_recommend_sse(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "alice")
    r = client.post("/recommend", json={"query": "蓝牙"}, headers=_h(token))
    assert r.status_code == 200
    assert "event: recommend" in r.text
    assert "event: done" in r.text


def test_chat_sse(api):
    client, factory = api
    _seed(factory)
    token = _login(client, "alice")
    r = client.post("/chat", json={"message": "怎么退款"}, headers=_h(token))
    assert r.status_code == 200
    assert "event: delta" in r.text


# ---------- CRUD / 物流 ----------

def test_update_product_admin(api):
    client, factory = api
    ids = _seed(factory)
    admin = _login(client, "admin")
    r = client.put(f"/products/{ids['product_id']}", json={"price": "299.00"}, headers=_h(admin))
    assert r.status_code == 200
    s = factory()
    assert str(s.get(Product, ids["product_id"]).price) == "299.00"
    s.close()


def test_order_with_logistics(api):
    client, factory = api
    ids = _seed(factory)
    alice = _login(client, "alice")
    r = client.get(f"/orders/{ids['order_id']}", headers=_h(alice))
    assert r.status_code == 200
    data = r.json()["data"]
    assert "order" in data and "logistics" in data
    assert data["logistics"]["status"] == "not_shipped"


def test_cart_operations(api):
    client, factory = api
    ids = _seed(factory)
    alice = _login(client, "alice")
    r = client.post("/cart/items", json={"product_id": ids["product_id"], "quantity": 2}, headers=_h(alice))
    assert r.status_code == 200
    cart = client.get("/cart", headers=_h(alice)).json()["data"]
    assert len(cart) == 1
    item_id = cart[0]["id"]
    client.put(f"/cart/items/{item_id}", json={"quantity": 5}, headers=_h(alice))
    client.delete(f"/cart/items/{item_id}", headers=_h(alice))
    assert client.get("/cart", headers=_h(alice)).json()["data"] == []


def test_refund_abandon(api):
    """放弃退款审批：审批门 cancelled，订单恢复。"""
    client, factory = api
    ids = _seed(factory)
    alice = _login(client, "alice")
    admin = _login(client, "admin")
    r = client.post("/tickets/refund", json={"order_id": ids["order_id"], "reason": "不想要了"}, headers=_h(alice))
    ticket_id = r.json()["data"]["ticket_id"]

    r2 = client.post(f"/tickets/{ticket_id}/abandon", json={}, headers=_h(admin))
    assert r2.status_code == 200
    assert r2.json()["data"]["gate_status"] == "cancelled"

    s = factory()
    order = s.get(Order, ids["order_id"])
    assert order.status == OrderStatus.paid  # 恢复到退款前状态
    s.close()


def test_admin_knowledge_and_audit(api):
    """知识库 CRUD + LLM 审计（仅 admin），客户越权 403。"""
    client, factory = api
    _seed(factory)
    admin = _login(client, "admin")
    alice = _login(client, "alice")

    assert client.get("/admin/knowledge", headers=_h(alice)).status_code == 403

    r = client.post("/admin/knowledge",
                    json={"source_id": "src_x", "type": "faq", "title": "FAQ", "collection": "faq_knowledge"},
                    headers=_h(admin))
    assert r.status_code == 200

    items = client.get("/admin/knowledge", headers=_h(admin)).json()["data"]["items"]
    assert any(k["source_id"] == "src_x" for k in items)
    kid = next(k["id"] for k in items if k["source_id"] == "src_x")
    assert client.delete(f"/admin/knowledge/{kid}", headers=_h(admin)).status_code == 200

    assert client.get("/admin/llm-interactions", headers=_h(admin)).status_code == 200


def test_admin_config_versioning(api):
    """模型/Prompt 配置版本化：写入 → 新版本 → 回滚。"""
    client, factory = api
    _seed(factory)
    admin = _login(client, "admin")
    alice = _login(client, "alice")
    assert client.get("/admin/config", headers=_h(alice)).status_code == 403

    r = client.post("/admin/config", json={"key": "prompt_chat", "value": "你好", "note": "init"}, headers=_h(admin))
    assert r.json()["data"]["version"] == "1.0.0"

    r2 = client.post("/admin/config", json={"key": "prompt_chat", "value": "你好啊", "note": "v2"}, headers=_h(admin))
    assert r2.json()["data"]["version"] == "1.0.1"

    items = client.get("/admin/config", headers=_h(admin)).json()["data"]["items"]
    assert any(c["key"] == "prompt_chat" and c["version"] == "1.0.1" for c in items)

    r3 = client.post("/admin/config/prompt_chat/rollback", json={}, headers=_h(admin))
    assert r3.status_code == 200
    assert r3.json()["data"]["version"] == "1.0.2"  # 回滚记为一次新版本
