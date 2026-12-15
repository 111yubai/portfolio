"""query_order 工具 Eval 测试：正常 + 边界 + 异常 + docstring + 白名单 + 返回结构。"""
from __future__ import annotations

from decimal import Decimal

from app.enums import LogisticsStatus, OrderStatus, PaymentMethod, ProductStatus, UserRole
from app.models import Category, Order, OrderItem, Product, User
from app.tools import allows, dispatch, get, query_order
from app.tools.registry import register


def _seed(session):
    alice = User(username="alice", password_hash="x", role=UserRole.customer)
    bob = User(username="bob", password_hash="x", role=UserRole.customer)
    session.add_all([alice, bob])
    session.commit()
    cat = Category(name="数码", slug="elec")
    session.add(cat)
    session.commit()
    p = Product(sku="P1", name="蓝牙耳机", price=Decimal("199.00"), category_id=cat.id,
                stock_quantity=10, status=ProductStatus.on_sale)
    session.add(p)
    session.commit()
    order = Order(order_no="o12345678", user_id=alice.id, status=OrderStatus.shipped,
                  total_amount=Decimal("199.00"), pay_amount=Decimal("199.00"),
                  payment_method=PaymentMethod.wechat, logistics_company="顺丰",
                  tracking_no="SF123456", logistics_status=LogisticsStatus.in_transit)
    session.add(order)
    session.commit()
    item = OrderItem(order_id=order.id, product_id=p.id, product_name="蓝牙耳机", sku="P1",
                     unit_price=Decimal("199.00"), quantity=1, subtotal=Decimal("199.00"))
    session.add(item)
    session.commit()
    return {"alice_id": alice.id, "bob_id": bob.id, "order_no": order.order_no}


# ---------- 正常 ----------

def test_query_order_normal(session):
    ids = _seed(session)
    r = query_order(session, ids["order_no"], {"sub": ids["alice_id"], "role": "customer"})
    assert r["status"] == "FOUND"
    assert r["order"]["id"] == "o12345678"
    assert r["order"]["state"] == "shipped"
    assert len(r["order"]["items"]) == 1
    assert r["order"]["items"][0]["product_name"] == "蓝牙耳机"
    assert r["order"]["total"] == 199.0
    assert r["order"]["logistics"]["carrier"] == "顺丰"
    assert r["order"]["logistics"]["tracking_no"] == "SF123456"
    assert r["order"]["logistics"]["latest"] == "in_transit"


def test_query_order_agent_can_view(session):
    ids = _seed(session)
    r = query_order(session, ids["order_no"], {"sub": 999, "role": "agent"})
    assert r["status"] == "FOUND"


# ---------- 边界 / 异常 ----------

def test_query_order_param_invalid(session):
    _seed(session)
    user = {"sub": 1, "role": "customer"}
    assert "error" in query_order(session, "", user)          # 空
    assert "error" in query_order(session, "short", user)     # <8
    assert "error" in query_order(session, "x" * 33, user)    # >32
    assert "error" in query_order(session, 12345678, user)    # 非字符串


def test_query_order_not_found(session):
    _seed(session)
    r = query_order(session, "o99999999", {"sub": 1, "role": "customer"})
    assert r == {"error": "订单不存在或无权查看"}


def test_query_order_forbidden_customer(session):
    ids = _seed(session)
    r = query_order(session, ids["order_no"], {"sub": ids["bob_id"], "role": "customer"})
    assert r == {"error": "订单不存在或无权查看"}


# ---------- docstring 四段式 ----------

def test_docstring_four_parts():
    doc = query_order.__doc__
    for part in ("何时用", "会发生什么", "下一步", "NOT for"):
        assert part in doc, f"docstring 缺段：{part}"
    assert "recommend_product" in doc  # 与相似工具区分


# ---------- 返回结构 / 类型 ----------

def test_return_structure_types(session):
    ids = _seed(session)
    r = query_order(session, ids["order_no"], {"sub": ids["alice_id"], "role": "customer"})
    assert set(r.keys()) == {"status", "order"}
    assert isinstance(r["status"], str)
    o = r["order"]
    assert set(o.keys()) == {"id", "state", "items", "total", "logistics"}
    assert isinstance(o["id"], str)
    assert isinstance(o["state"], str)
    assert isinstance(o["items"], list)
    assert isinstance(o["total"], float)
    assert set(o["logistics"].keys()) == {"carrier", "tracking_no", "latest"}


# ---------- 注册元数据 / persona 白名单 ----------

def test_registry_metadata():
    tool = get("query_order")
    assert tool is not None
    assert tool.personas == ["customer", "agent"]
    assert tool.call_limit == 5
    assert tool.destructive is False
    assert tool.params["required"] == ["order_id"]
    assert "order_id" in tool.params["properties"]


def test_persona_deny_by_default():
    assert allows("query_order", "customer") is True
    assert allows("query_order", "agent") is True
    assert allows("query_order", "admin") is False      # 未声明 → deny
    assert allows("query_order", "unknown") is False
    assert allows("unknown_tool", "customer") is False  # 未知工具 → deny


# ---------- 统一分发（参数校验 / 非 JSON 拦截 / 缺字段补全 / 不裸抛） ----------

def test_dispatch_success(session):
    ids = _seed(session)
    r = dispatch("query_order", session, {"sub": ids["alice_id"], "role": "customer"},
                 {"order_id": ids["order_no"]})
    assert r["status"] == "FOUND"


def test_dispatch_param_missing(session):
    _seed(session)
    r = dispatch("query_order", session, {"sub": 1, "role": "customer"}, {})
    assert "error" in r and "order_id" in r["error"]


def test_dispatch_admin_denied(session):
    _seed(session)
    r = dispatch("query_order", session, {"sub": 1, "role": "admin"}, {"order_id": "o12345678"})
    assert "error" in r and "deny" in r["error"]


def test_dispatch_no_bare_exception(session):
    def boom(session, user=None, **kw):
        raise RuntimeError("boom")

    register("boom_tool", personas=["customer"], call_limit=1, destructive=False,
             params={"required": []})(boom)
    r = dispatch("boom_tool", session, {"sub": 1, "role": "customer"}, {})
    assert r == {"error": "工具执行异常：boom"}


def test_dispatch_non_json_intercept(session):
    def bad(session, user=None, **kw):
        return object()  # 非 JSON

    register("bad_tool", personas=["customer"], call_limit=1, destructive=False,
             params={"required": []})(bad)
    r = dispatch("bad_tool", session, {"sub": 1, "role": "customer"}, {})
    assert "error" in r and "非 JSON" in r["error"]


def test_dispatch_missing_field_fill(session):
    def partial(session, user=None, **kw):
        return {"status": "FOUND", "order": {"id": "x"}}  # 缺字段

    returns = {"status": "FOUND", "order": {"id": "", "state": "", "items": [],
               "total": 0.0, "logistics": {"carrier": "", "tracking_no": "", "latest": ""}}}
    register("partial_tool", personas=["customer"], call_limit=1, destructive=False,
             params={"required": []}, returns=returns)(partial)
    r = dispatch("partial_tool", session, {"sub": 1, "role": "customer"}, {})
    assert r["status"] == "FOUND"
    assert r["order"]["state"] == ""          # 缺字段补全
    assert r["order"]["items"] == []
    assert r["order"]["logistics"]["carrier"] == ""
