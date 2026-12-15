"""规则预警引擎测试：触发 / 不触发 / 幂等 / 处理 / 阈值回退 / 通知。"""
from __future__ import annotations

from app.warning import WarningEngine, rule_negative_rate, rule_stock


# ---------- 触发：库存<5 → 生成预警 ----------

def test_trigger_stock_low(session):
    engine = WarningEngine()
    r = engine.scan(session, [{"product_id": "p1", "stock_quantity": 3}], today="2026-12-13")
    assert r["count"] == 1
    w = engine.get_warning(session, r["warnings"][0])
    assert w["rule_key"] == "stock"
    assert w["status"] == "open"
    assert "库存" in w["basis"]  # 附依据


def test_trigger_with_notify(session):
    notified = []

    def notifier(w):
        notified.append(w.warning_id)
        return True

    engine = WarningEngine(notifier=notifier)
    r = engine.scan(session, [{"product_id": "p1", "stock_quantity": 2}], today="2026-12-13")
    assert notified == r["warnings"]  # 触发通知
    assert engine.get_warning(session, r["warnings"][0])["notify_status"] == "sent"


# ---------- 不触发：库存充足 → 无预警 ----------

def test_no_trigger_stock_sufficient(session):
    engine = WarningEngine()
    r = engine.scan(session, [{"product_id": "p1", "stock_quantity": 100}], today="2026-12-13")
    assert r["count"] == 0


def test_no_data_no_warning(session):
    engine = WarningEngine()
    assert engine.scan(session, [], today="2026-12-13")["count"] == 0  # 无数据不报错


# ---------- 幂等：同日重复只预警一次 ----------

def test_idempotent_same_day(session):
    engine = WarningEngine()
    products = [{"product_id": "p1", "stock_quantity": 3}]
    r1 = engine.scan(session, products, today="2026-12-13")
    r2 = engine.scan(session, products, today="2026-12-13")
    assert r1["count"] == 1
    assert r2["count"] == 0  # 同日不重复


# ---------- 处理：关闭预警 ----------

def test_close_warning(session):
    engine = WarningEngine()
    r = engine.scan(session, [{"product_id": "p1", "stock_quantity": 3}], today="2026-12-13")
    wid = r["warnings"][0]
    assert engine.close(session, wid)["status"] == "closed"
    assert engine.get_warning(session, wid)["status"] == "closed"
    # 处理记录可查
    assert any(w["status"] == "closed" for w in engine.list_warnings(session, status="closed"))


# ---------- 阈值回退默认 / 规则独立 ----------

def test_invalid_threshold_fallback():
    engine = WarningEngine(thresholds={"stock": "abc", "negative_rate": -1})
    assert engine.thresholds["stock"] == 5.0        # 非法 → 回退默认
    assert engine.thresholds["negative_rate"] == 0.10


def test_rule_independent():
    assert rule_stock({"stock_quantity": 3}, 5)["hit"] is True
    assert rule_stock({"stock_quantity": 10}, 5)["hit"] is False
    assert rule_negative_rate({"negative_rate": 0.15}, 0.10)["hit"] is True
    assert rule_negative_rate({"negative_rate": 0.02}, 0.10)["hit"] is False


# ---------- 通知失败 → 预警记录仍保留 ----------

def test_notify_failure_keeps_warning(session):
    def failing_notifier(w):
        raise RuntimeError("通知失败")

    engine = WarningEngine(notifier=failing_notifier)
    r = engine.scan(session, [{"product_id": "p1", "stock_quantity": 3}], today="2026-12-13")
    assert r["count"] == 1  # 预警记录仍保留
    w = engine.get_warning(session, r["warnings"][0])
    assert w["notify_status"] == "failed"
