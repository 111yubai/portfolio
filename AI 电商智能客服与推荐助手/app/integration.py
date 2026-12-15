"""第三方系统集成：OAuth2 支付（微信/支付宝）+ 承运方物流，标准协议优先。

- 凭证从 .env 读（不进代码/不进 git）；集成点封装成独立 connector，可开关；
- 失败降级：集成挂了不阻塞主流程（支付失败返回 degraded）；
- 集成操作写审计日志（integration_events）；回传数据幂等，重复回调不重复入库。
"""
from __future__ import annotations

import os
from typing import Any, Callable, Optional
from uuid import uuid4

from sqlalchemy import select

from .models import IntegrationEvent


# ---------- 凭证（.env） ----------

def load_payment_config() -> dict:
    return {
        "client_id": os.getenv("PAYMENT_CLIENT_ID", ""),
        "client_secret": os.getenv("PAYMENT_CLIENT_SECRET", ""),
        "token_url": os.getenv("PAYMENT_TOKEN_URL", "https://api.pay.example.com/oauth/token"),
        "pay_url": os.getenv("PAYMENT_API_URL", "https://api.pay.example.com/v1/pay"),
    }


def load_carrier_config() -> dict:
    return {
        "api_key": os.getenv("CARRIER_API_KEY", ""),
        "base_url": os.getenv("CARRIER_API_URL", "https://api.carrier.example.com"),
    }


# ---------- OAuth2（标准协议：客户端凭证） ----------

class OAuth2Client:
    """OAuth2 client_credentials 授权（标准协议，不自造轮子）。"""

    def __init__(self, token_url: str, client_id: str, client_secret: str,
                 post: Optional[Callable] = None):
        self.token_url = token_url
        self.client_id = client_id
        self.client_secret = client_secret
        self._post = post

    def get_access_token(self) -> str:
        resp = self._do_post(self.token_url, data={
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        })
        resp.raise_for_status()
        return resp.json()["access_token"]

    def _do_post(self, url, **kwargs):
        if self._post is not None:
            return self._post(url, **kwargs)
        import requests  # 惰性导入

        return requests.post(url, **kwargs)


def _do_post(post: Optional[Callable], url: str, **kwargs):
    if post is not None:
        return post(url, **kwargs)
    import requests

    return requests.post(url, **kwargs)


# ---------- Connectors（可开关 + 降级） ----------

class PaymentConnector:
    """支付（微信/支付宝）：OAuth2 + 支付 API。失败降级，不阻塞主流程。"""
    name = "payment"

    def __init__(self, config: Optional[dict] = None, post: Optional[Callable] = None):
        self.config = config or load_payment_config()
        self._post = post
        self.warnings: list = []
        self.enabled = bool(self.config.get("client_id") and self.config.get("client_secret"))
        if not self.enabled:
            self.warnings.append("支付凭证缺失，支付集成已禁用")

    def create_payment(self, order_no: str, amount: float) -> dict:
        if not self.enabled:
            return {"status": "degraded", "reason": "支付凭证缺失"}
        try:
            token = OAuth2Client(
                self.config["token_url"], self.config["client_id"], self.config["client_secret"],
                post=self._post,
            ).get_access_token()
            resp = _do_post(self._post, self.config["pay_url"],
                            json={"order_no": order_no, "amount": amount},
                            headers={"Authorization": f"Bearer {token}"}, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            return {"status": "ok", "transaction_id": data.get("transaction_id"), "pay_url": data.get("pay_url")}
        except Exception as e:  # 超时/凭证错/版本不兼容 → 降级，不阻塞
            return {"status": "degraded", "reason": f"支付集成失败：{e}"}


class LogisticsConnector:
    """承运方物流：轨迹查询 API。失败降级。"""
    name = "logistics"

    def __init__(self, config: Optional[dict] = None, post: Optional[Callable] = None):
        self.config = config or load_carrier_config()
        self._post = post
        self.warnings: list = []
        self.enabled = bool(self.config.get("api_key"))
        if not self.enabled:
            self.warnings.append("承运方凭证缺失，物流集成已禁用")

    def query_tracking(self, tracking_no: str) -> dict:
        if not self.enabled:
            return {"status": "degraded", "reason": "承运方凭证缺失"}
        try:
            resp = _do_post(self._post, f"{self.config['base_url']}/tracking/{tracking_no}",
                            headers={"X-API-Key": self.config["api_key"]}, timeout=10)
            resp.raise_for_status()
            return {"status": "ok", "tracking": resp.json()}
        except Exception as e:
            return {"status": "degraded", "reason": f"物流集成失败：{e}"}


# ---------- 集成管理器（审计 + 幂等） ----------

class IntegrationManager:
    """集成点统一入口：连接器可开关，操作写审计，回调幂等。"""

    def __init__(self, payment: Optional[PaymentConnector] = None,
                 logistics: Optional[LogisticsConnector] = None):
        self.payment = payment or PaymentConnector()
        self.logistics = logistics or LogisticsConnector()
        self.warnings = self.payment.warnings + self.logistics.warnings

    def create_payment(self, session, order_no: str, amount: float) -> dict:
        result = self.payment.create_payment(order_no, amount)
        # 审计（每次调用唯一键，避免与幂等键冲突）
        self._record(session, "payment", "create_payment", f"pay:{order_no}:{uuid4().hex[:8]}",
                     result["status"], result)
        return result

    def handle_callback(self, session, source: str, event_key: str, payload: Any = None) -> dict:
        """处理第三方回传（支付/物流），幂等去重 + 审计。重复回调不重复入库。"""
        if self._exists(session, event_key):
            return {"status": "duplicate", "event_key": event_key}
        self._record(session, source, "callback", event_key, "ok", payload)
        return {"status": "ok", "event_key": event_key}

    @staticmethod
    def _exists(session, event_key: str) -> bool:
        return session.execute(
            select(IntegrationEvent.id).where(IntegrationEvent.event_key == event_key)
        ).scalar_one_or_none() is not None

    @staticmethod
    def _record(session, source: str, operation: str, event_key: str, status: str, detail: Any) -> None:
        session.add(IntegrationEvent(event_key=event_key, source=source, operation=operation,
                                     status=status, detail=detail))
        session.commit()

    @staticmethod
    def count_events(session, event_key: Optional[str] = None) -> int:
        stmt = select(IntegrationEvent)
        if event_key:
            stmt = stmt.where(IntegrationEvent.event_key == event_key)
        return len(session.execute(stmt).scalars().all())
