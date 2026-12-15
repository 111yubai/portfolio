"""四层护栏测试：前置条件 / 限流 / 去重 / 审批 / 特殊字段剥离。"""
from __future__ import annotations

from decimal import Decimal

from app.enums import LogisticsStatus, OrderStatus, PaymentMethod, ProductStatus, UserRole
from app.models import Category, Order, Product, User
from app.tools import Guardrail, register
from app.tools.guardrail import _pre_refund


def _mock_tool(name, call_limit, destructive, handler):
    # personas=[]：仅用于护栏测试，不暴露给任何 persona（避免污染 persona 过滤）
    register(name, personas=[], call_limit=call_limit, destructive=destructive)(handler)


def _seed_order(session):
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
    order = Order(order_no="o12345678", user_id=alice.id, status=OrderStatus.paid,
                  total_amount=Decimal("199.00"), pay_amount=Decimal("199.00"),
                  payment_method=PaymentMethod.wechat, logistics_status=LogisticsStatus.not_shipped)
    session.add(order)
    session.commit()
    return {"alice": alice.id, "bob": bob.id, "order_no": order.order_no, "order_id": order.id}


# ---------- 四层全过 → 执行 ----------

def test_all_layers_pass():
    def echo(session, **kwargs):
        return {"ok": True, "value": kwargs.get("value")}

    _mock_tool("test_pass_tool", 5, False, echo)
    r = Guardrail().execute("test_pass_tool", None, {"sub": 1, "role": "customer"}, {"value": 42})
    assert r == {"ok": True, "value": 42}


# ---------- Layer 1 前置条件 ----------

def test_precondition_query_order_ownership(session):
    ids = _seed_order(session)
    g = Guardrail()
    # bob 查 alice 的订单 → 前置条件拦截（订单归属）
    r = g.execute("query_order", session, {"sub": ids["bob"], "role": "customer"},
                  {"order_id": ids["order_no"]})
    assert "error" in r and "不属于" in r["error"]
    # alice 查自己的 → 通过并执行
    r2 = g.execute("query_order", session, {"sub": ids["alice"], "role": "customer"},
                   {"order_id": ids["order_no"]})
    assert "error" not in r2 and r2.get("status") == "FOUND"


def test_pre_refund_direct(session):
    ids = _seed_order(session)  # status=paid
    assert _pre_refund(session, {"sub": 1}, {"order_id": ids["order_id"]}) is None  # 可退款

    order = session.get(Order, ids["order_id"])
    order.status = OrderStatus.cancelled
    session.commit()
    err = _pre_refund(session, {"sub": 1}, {"order_id": ids["order_id"]})
    assert "不允许退款" in err

    assert _pre_refund(session, {"sub": 1}, {"order_id": 99999}) == "订单不存在"


# ---------- Layer 2 限流 call_limit ----------

def test_call_limit_block():
    def echo(session, **kwargs):
        return {"ok": True}

    _mock_tool("test_limit_tool", 2, False, echo)
    g = Guardrail()
    assert "error" not in g.execute("test_limit_tool", None, {"sub": 1, "role": "c"}, {"v": 1})
    assert "error" not in g.execute("test_limit_tool", None, {"sub": 1, "role": "c"}, {"v": 2})
    r3 = g.execute("test_limit_tool", None, {"sub": 1, "role": "c"}, {"v": 3})
    assert "call_limit" in r3["error"]


# ---------- Layer 3 去重（排序后） ----------

def test_dedup_block_sorted_args():
    def echo(session, **kwargs):
        return {"ok": True}

    _mock_tool("test_dedup_tool", 10, False, echo)
    g = Guardrail()
    assert "error" not in g.execute("test_dedup_tool", None, {"sub": 1, "role": "c"}, {"a": 1, "b": 2})
    # 参数顺序不同但内容相同 → 排序后视为重复
    r2 = g.execute("test_dedup_tool", None, {"sub": 1, "role": "c"}, {"b": 2, "a": 1})
    assert "去重" in r2["error"]


# ---------- Layer 4 审批 ----------

def test_approval_blocked():
    def delete(session, **kwargs):
        return {"deleted": True}

    _mock_tool("test_destructive_tool", 10, True, delete)
    r = Guardrail().execute("test_destructive_tool", None, {"sub": 1, "role": "c"}, {})
    assert r == {"error": "requires_approval_blocked"}

    r2 = Guardrail(approved={"test_destructive_tool"}).execute(
        "test_destructive_tool", None, {"sub": 1, "role": "c"}, {})
    assert r2 == {"deleted": True}


# ---------- 执行后剥离特殊字段 ----------

def test_strip_fields():
    def strip_tool(session, **kwargs):
        return {"result": "ok", "_component": "internal", "_route": "/x",
                "nested": {"_component": "y", "keep": 1}}

    _mock_tool("test_strip_tool", 5, False, strip_tool)
    r = Guardrail().execute("test_strip_tool", None, {"sub": 1, "role": "c"}, {})
    assert "_component" not in r and "_route" not in r
    assert r["result"] == "ok"
    assert r["nested"] == {"keep": 1}  # 嵌套也剥离
