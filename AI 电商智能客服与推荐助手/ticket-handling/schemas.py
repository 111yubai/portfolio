"""ticket-handling 技能：Pydantic 数据结构（请求与响应分开建模，与 tools.yaml 一致）。"""
from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class RefundType(str, Enum):
    no_reason = "no_reason"   # 7 天无理由
    quality = "quality"       # 质量问题（需凭证）


class ComplaintLevel(str, Enum):
    general = "general"       # 一般
    serious = "serious"       # 严重
    urgent = "urgent"         # 紧急（立即转人工）


# ================= 请求模型 =================

class CreateRefundTicketRequest(BaseModel):
    order_id: int = Field(gt=0, description="订单 ID")
    refund_type: RefundType = Field(description="退款条件")
    reason: str = Field(min_length=1, max_length=200, description="退款原因")
    evidence: Optional[str] = Field(default=None, description="凭证（质量问题必填）")
    refund_amount: Optional[float] = Field(default=None, gt=0, description="退款金额（可选）")


class QueryOrderRequest(BaseModel):
    order_id: str = Field(min_length=8, max_length=32, description="订单号")


class EscalateTicketRequest(BaseModel):
    ticket_id: str = Field(min_length=1, description="工单号")
    level: ComplaintLevel = Field(default=ComplaintLevel.general, description="投诉分级")


# ================= 响应模型 =================

class OrderItem(BaseModel):
    product_name: str = ""
    quantity: int = 0
    unit_price: float = 0.0


class Logistics(BaseModel):
    carrier: str = ""
    tracking_no: str = ""
    latest: str = ""


class OrderInfo(BaseModel):
    id: str = ""
    state: str = ""
    items: List[OrderItem] = Field(default_factory=list)
    total: float = 0.0
    logistics: Logistics = Field(default_factory=Logistics)


class QueryOrderResponse(BaseModel):
    status: str = "FOUND"
    order: OrderInfo = Field(default_factory=OrderInfo)


class CreateRefundTicketResponse(BaseModel):
    ticket_id: str = ""
    gate_status: str = "pending"
    needs_human_review: bool = True


class EscalateTicketResponse(BaseModel):
    ticket_id: str = ""
    escalated: bool = False
    level: str = "general"
