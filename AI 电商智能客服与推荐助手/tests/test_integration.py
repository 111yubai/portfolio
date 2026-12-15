"""第三方集成测试：正常回调 / 幂等 / 降级 / 凭证缺失 / 审计。"""
from __future__ import annotations

import requests

from app.integration import IntegrationManager, PaymentConnector


class _Resp:
    def __init__(self, data=None, status=200, exc=None):
        self._data = data
        self.status_code = status
        self._exc = exc

    def raise_for_status(self):
        if self._exc:
            raise self._exc
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")

    def json(self):
        return self._data


def _pay_config():
    return {"client_id": "id", "client_secret": "sec",
            "token_url": "https://pay.example.com/oauth/token",
            "pay_url": "https://pay.example.com/v1/pay"}


# ---------- 集成：正常回调 → 数据入库 ----------

def test_normal_callback(session):
    mgr = IntegrationManager()
    r = mgr.handle_callback(session, "logistics", "evt1", {"tracking_no": "SF123"})
    assert r["status"] == "ok"
    assert mgr.count_events(session, "evt1") == 1  # 入库


# ---------- 幂等：重复回调 → 不重复入库 ----------

def test_idempotent_callback(session):
    mgr = IntegrationManager()
    mgr.handle_callback(session, "logistics", "evt1", {"tracking_no": "SF123"})
    r2 = mgr.handle_callback(session, "logistics", "evt1", {"tracking_no": "SF123"})
    assert r2["status"] == "duplicate"
    assert mgr.count_events(session, "evt1") == 1  # 只入库一次


# ---------- 降级：第三方挂了 → 主流程不受影响 ----------

def test_degrade_payment_timeout(session):
    def fake_post(url, **kwargs):
        raise requests.exceptions.Timeout("timeout")

    conn = PaymentConnector(config=_pay_config(), post=fake_post)
    mgr = IntegrationManager(payment=conn)
    r = mgr.create_payment(session, "o1", 100.0)
    assert r["status"] == "degraded"  # 降级，不阻塞
    assert "失败" in r["reason"]


# ---------- 凭证缺失 → 告警不崩溃 ----------

def test_missing_credentials():
    conn = PaymentConnector(config={"client_id": "", "client_secret": ""})
    assert conn.enabled is False
    assert conn.warnings  # 启动告警
    assert conn.create_payment("o1", 100.0)["status"] == "degraded"


# ---------- 正常支付 + 审计 ----------

def test_payment_success_and_audit(session):
    def fake_post(url, **kwargs):
        if "oauth/token" in url:
            return _Resp({"access_token": "tok123"})
        return _Resp({"transaction_id": "txn1", "pay_url": "https://pay.example.com/x"})

    conn = PaymentConnector(config=_pay_config(), post=fake_post)
    mgr = IntegrationManager(payment=conn)
    r = mgr.create_payment(session, "o1", 100.0)
    assert r["status"] == "ok"
    assert r["transaction_id"] == "txn1"
    # 审计已写（integration_events 有记录）
    assert mgr.count_events(session) == 1
