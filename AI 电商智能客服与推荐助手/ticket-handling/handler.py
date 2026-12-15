"""ticket-handling 技能处理器：HTTP 客户端 + 参数校验 + 领域规则 + 错误兜底。

每个工具一个方法，返回 JSON dict；失败返回 {"error": 具体原因}，禁止裸抛异常。
"""
from __future__ import annotations

import requests
from pydantic import ValidationError

from schemas import (
    ComplaintLevel,
    CreateRefundTicketRequest,
    CreateRefundTicketResponse,
    EscalateTicketRequest,
    EscalateTicketResponse,
    QueryOrderRequest,
    QueryOrderResponse,
    RefundType,
)


class BaseSkillHandler:
    """技能基类：统一 HTTP 请求（超时/连接错误转 error，不裸抛 requests 异常）。"""

    base_url = "http://localhost:8000"
    timeout = 10.0

    def __init__(self, base_url=None, token=None, timeout=None):
        self.base_url = base_url or type(self).base_url
        self.token = token
        self.timeout = timeout if timeout is not None else type(self).timeout

    # ---- 校验 ----
    def _validate(self, model, data):
        try:
            return model(**data), None
        except ValidationError as e:
            return None, {"error": "参数校验失败：" + self._fmt_validation(e)}

    @staticmethod
    def _fmt_validation(e):
        return "；".join(
            f"{'.'.join(str(x) for x in err.get('loc', []))}: {err.get('msg', '')}"
            for err in e.errors()
        )

    # ---- HTTP ----
    def _request(self, method, path, json_body=None):
        url = f"{self.base_url}{path}"
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            resp = requests.request(method, url, json=json_body, headers=headers, timeout=self.timeout)
        except requests.exceptions.Timeout:
            return {"error": f"后端超时：{path} 超过 {self.timeout}s 无响应"}
        except requests.exceptions.RequestException as e:
            return {"error": f"后端请求失败：{e}"}
        if resp.status_code >= 400:
            return self._http_error(resp)
        try:
            return resp.json()
        except ValueError:
            return {"error": f"后端返回非 JSON：{path}"}

    def _http_error(self, resp):
        try:
            data = resp.json()
        except ValueError:
            return {"error": f"后端错误 HTTP {resp.status_code}"}
        detail = data.get("detail", "")
        code = data.get("error_code", "")
        return {"error": f"后端错误 {resp.status_code} {code}：{detail}"}

    # ---- 分发 ----
    def run(self, tool_name, **kwargs):
        method = getattr(self, tool_name, None)
        if method is None:
            return {"error": f"未知工具：{tool_name}"}
        try:
            return method(**kwargs)
        except Exception as e:  # noqa: BLE001 —— 兜底，不向上裸抛
            return {"error": f"工具执行异常：{e}"}

    # ---- 数值兜底 ----
    @staticmethod
    def _to_float(v, default=0.0):
        try:
            return float(v)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _to_int(v, default=0):
        try:
            return int(v)
        except (TypeError, ValueError):
            return default


class TicketHandlingHandler(BaseSkillHandler):
    """电商售后工单处理技能。"""

    # ---- 工具 1：create_refund_ticket ----
    def create_refund_ticket(self, order_id=None, refund_type=None, reason=None,
                             evidence=None, refund_amount=None):
        req, err = self._validate(CreateRefundTicketRequest, dict(
            order_id=order_id, refund_type=refund_type, reason=reason,
            evidence=evidence, refund_amount=refund_amount,
        ))
        if err:
            return err

        # 领域规则：质量问题需凭证
        if req.refund_type == RefundType.quality and not req.evidence:
            return {"error": "质量问题退款需提供凭证（evidence）"}

        body = {"order_id": req.order_id, "reason": req.reason}
        if req.refund_amount is not None:
            body["refund_amount"] = req.refund_amount
        result = self._request("POST", "/tickets/refund", json_body=body)
        if "error" in result:
            return result
        data = result.get("data", result) or {}
        gate_status = data.get("gate_status", "pending")
        return CreateRefundTicketResponse(
            ticket_id=data.get("ticket_id", ""),
            gate_status=gate_status,
            needs_human_review=(gate_status == "pending"),
        ).model_dump(mode="json")

    # ---- 工具 2：query_order ----
    def query_order(self, order_id=None):
        req, err = self._validate(QueryOrderRequest, {"order_id": order_id})
        if err:
            return err

        result = self._request("GET", f"/orders/{req.order_id}")
        if "error" in result:
            return result
        data = result.get("data", result) or {}
        order = data.get("order") or {}
        logistics = data.get("logistics") or {}
        return QueryOrderResponse(
            status="FOUND",
            order={
                "id": str(order.get("order_no", order.get("id", ""))),
                "state": str(order.get("status", "")),
                "items": [
                    {"product_name": it.get("product_name", ""),
                     "quantity": self._to_int(it.get("quantity"), 0),
                     "unit_price": self._to_float(it.get("unit_price"), 0.0)}
                    for it in (order.get("items") or [])
                ],
                "total": self._to_float(order.get("total_amount") or order.get("pay_amount"), 0.0),
                "logistics": {
                    "carrier": logistics.get("company", ""),
                    "tracking_no": logistics.get("tracking_no", ""),
                    "latest": logistics.get("status", ""),
                },
            },
        ).model_dump(mode="json")

    # ---- 工具 3：escalate_ticket ----
    def escalate_ticket(self, ticket_id=None, level="general"):
        req, err = self._validate(EscalateTicketRequest, {"ticket_id": ticket_id, "level": level})
        if err:
            return err

        result = self._request("POST", f"/tickets/{req.ticket_id}/escalate")
        if "error" in result:
            return result
        data = result.get("data", result) or {}
        return EscalateTicketResponse(
            ticket_id=data.get("ticket_id", req.ticket_id),
            escalated=bool(data.get("escalated", True)),
            level=req.level.value,
        ).model_dump(mode="json")
