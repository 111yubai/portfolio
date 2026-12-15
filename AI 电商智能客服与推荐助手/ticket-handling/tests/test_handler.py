"""ticket-handling 技能 Eval 测试：正常 + 边界 + 异常（mock 后端，不真实联网）。"""
from __future__ import annotations

from pathlib import Path

import requests

from handler import BaseSkillHandler, TicketHandlingHandler
from schemas import (
    CreateRefundTicketResponse,
    EscalateTicketResponse,
    QueryOrderResponse,
)

SKILL_DIR = Path(__file__).resolve().parent.parent


class _Resp:
    def __init__(self, data, status=200):
        self.status_code = status
        self._data = data

    def json(self):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data


def _mock(monkeypatch, *, data=None, status=200, timeout=False, error=None):
    def req(method, url, **kwargs):
        if timeout:
            raise requests.exceptions.Timeout("timeout")
        if error is not None:
            raise error
        return _Resp(data, status)
    monkeypatch.setattr(requests, "request", req)


# ---------- 正常调用 ----------

def test_create_refund_ticket_normal(monkeypatch):
    h = TicketHandlingHandler()
    _mock(monkeypatch, data={"code": "OK", "message": "success",
                             "data": {"ticket_id": "ticket_1", "gate_status": "pending", "created": True}})
    r = h.create_refund_ticket(order_id=1, refund_type="no_reason", reason="不想要了")
    assert "error" not in r
    assert r["ticket_id"] == "ticket_1"
    assert r["gate_status"] == "pending"
    assert r["needs_human_review"] is True
    CreateRefundTicketResponse.model_validate(r)  # 与 output_schema 一致


def test_query_order_normal(monkeypatch):
    h = TicketHandlingHandler()
    _mock(monkeypatch, data={"code": "OK", "data": {
        "order": {"order_no": "o12345678", "status": "shipped",
                  "items": [{"product_name": "蓝牙耳机", "quantity": 1, "unit_price": 199.0}],
                  "total_amount": 199.0},
        "logistics": {"company": "顺丰", "tracking_no": "SF123", "status": "in_transit"},
    }})
    r = h.query_order(order_id="o12345678")
    assert r["status"] == "FOUND"
    assert r["order"]["id"] == "o12345678"
    assert r["order"]["state"] == "shipped"
    assert r["order"]["items"][0]["product_name"] == "蓝牙耳机"
    assert r["order"]["total"] == 199.0
    assert r["order"]["logistics"]["latest"] == "in_transit"
    QueryOrderResponse.model_validate(r)


def test_escalate_ticket_normal(monkeypatch):
    h = TicketHandlingHandler()
    _mock(monkeypatch, data={"code": "OK", "data": {"ticket_id": "t1", "escalated": True}})
    r = h.escalate_ticket(ticket_id="t1", level="urgent")
    assert r["ticket_id"] == "t1"
    assert r["escalated"] is True
    assert r["level"] == "urgent"
    EscalateTicketResponse.model_validate(r)


# ---------- 边界：缺参数 / 非法枚举 ----------

def test_missing_required_param(monkeypatch):
    h = TicketHandlingHandler()
    r = h.create_refund_ticket(refund_type="no_reason", reason="x")  # 缺 order_id
    assert "error" in r
    assert "order_id" in r["error"]


def test_invalid_enum(monkeypatch):
    h = TicketHandlingHandler()
    r = h.create_refund_ticket(order_id=1, refund_type="unknown", reason="x")
    assert "error" in r
    assert "refund_type" in r["error"]


def test_invalid_escalate_level(monkeypatch):
    h = TicketHandlingHandler()
    r = h.escalate_ticket(ticket_id="t1", level="critical")
    assert "error" in r
    assert "level" in r["error"]


def test_query_order_param_too_short(monkeypatch):
    h = TicketHandlingHandler()
    r = h.query_order(order_id="short")  # <8
    assert "error" in r


# ---------- 领域规则 ----------

def test_quality_requires_evidence(monkeypatch):
    h = TicketHandlingHandler()
    r = h.create_refund_ticket(order_id=1, refund_type="quality", reason="有质量问题")  # 无凭证
    assert r == {"error": "质量问题退款需提供凭证（evidence）"}


# ---------- 后端异常 ----------

def test_backend_timeout(monkeypatch):
    h = TicketHandlingHandler(timeout=1)
    _mock(monkeypatch, timeout=True)
    r = h.query_order(order_id="o12345678")
    assert "error" in r and "超时" in r["error"]


def test_backend_http_error(monkeypatch):
    h = TicketHandlingHandler()
    _mock(monkeypatch, data={"detail": "订单不存在", "error_code": "NOT_FOUND"}, status=404)
    r = h.query_order(order_id="o12345678")
    assert "error" in r and "404" in r["error"]


# ---------- 空结果 ----------

def test_empty_list(monkeypatch):
    h = TicketHandlingHandler()
    _mock(monkeypatch, data={"code": "OK", "data": {
        "order": {"order_no": "o12345678", "status": "shipped", "items": [], "total_amount": 0.0},
        "logistics": {"company": "", "tracking_no": "", "status": ""},
    }})
    r = h.query_order(order_id="o12345678")
    assert "error" not in r
    assert r["order"]["items"] == []  # 空列表 → 空结构，不报错


# ---------- 分发 / 继承 ----------

def test_run_dispatch(monkeypatch):
    h = TicketHandlingHandler()
    _mock(monkeypatch, data={"code": "OK", "data": {"ticket_id": "t1", "escalated": True}})
    assert h.run("escalate_ticket", ticket_id="t1", level="general")["escalated"] is True
    assert "未知工具" in h.run("not_a_tool")["error"]


def test_inherits_base_handler():
    assert issubclass(TicketHandlingHandler, BaseSkillHandler)


# ---------- tools.yaml 完整性 / 与 schemas 一致 ----------

def test_tools_yaml_completeness():
    text = (SKILL_DIR / "tools.yaml").read_text(encoding="utf-8")
    assert "required: [order_id, refund_type, reason]" in text
    assert "required: [order_id]" in text
    assert "required: [ticket_id, level]" in text
    assert "enum: [no_reason, quality]" in text
    assert "enum: [general, serious, urgent]" in text
    assert "minimum: 1" in text
    assert "minLength: 8" in text and "maxLength: 32" in text
    assert "minLength: 1" in text and "maxLength: 200" in text
    assert "default: general" in text
    assert "exclusiveMinimum: 0" in text


def test_skill_md_sections():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for section in ("Overview", "Tools", "Rules", "Output Format", "Limitations"):
        assert f"## {section}" in text
    for key in ("name:", "description:", "version:", "author:", "metadata:"):
        assert key in text
