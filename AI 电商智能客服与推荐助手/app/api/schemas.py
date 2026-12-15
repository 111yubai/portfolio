"""统一响应/错误结构 + 实体响应模型（显式白名单，排除敏感/内部字段）+ 请求模型。"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------- 统一响应 ----------
class SuccessResponse(BaseModel):
    code: str = "OK"
    data: Any = None
    message: str = "success"


def ok(data: Any = None, message: str = "success") -> dict:
    """统一成功结构 {code, data, message}。"""
    return {"code": "OK", "data": data, "message": message}


class FieldError(BaseModel):
    field: str
    message: str


class ErrorResponse(BaseModel):
    detail: Any  # str 或 List[FieldError]
    error_code: str


# ---------- 实体响应模型（白名单，排除 password_hash / payment_txn_id / vector_id 等） ----------
class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    role: str
    display_name: Optional[str] = None
    email: Optional[str] = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    sku: str
    name: str
    price: Decimal
    stock_quantity: int
    category_id: int
    status: str
    tags: List[str] = []
    rating_avg: Decimal
    sales_count: int


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_no: str
    user_id: int
    status: str
    total_amount: Decimal
    pay_amount: Decimal
    payment_method: str
    logistics_status: str
    tracking_no: Optional[str] = None
    created_at: datetime


# ---------- 请求模型 ----------
class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=256)
    price: Decimal = Field(gt=0)
    category_id: int = Field(gt=0)
    stock_quantity: int = Field(default=0, ge=0)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    email: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class CartItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(default=1, ge=1)


class TicketCreate(BaseModel):
    order_id: Optional[int] = None
    type: str = "inquiry"  # refund / return / exchange / complaint / inquiry，端点校验
    reason: Optional[str] = None
    description: Optional[str] = None


class ProductUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=256)
    price: Optional[Decimal] = Field(default=None, gt=0)
    stock_quantity: Optional[int] = Field(default=None, ge=0)


class RecommendRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)


class ReviewCreate(BaseModel):
    product_id: int = Field(gt=0)
    rating: int = Field(ge=1, le=5)
    content: Optional[str] = None
    images: Optional[List[str]] = None


class ReviewAnalyzeRequest(BaseModel):
    product_id: int = Field(gt=0)


class CartItemUpdate(BaseModel):
    quantity: Optional[int] = Field(default=None, ge=1)
    selected: Optional[bool] = None


class RefundRequest(BaseModel):
    order_id: int = Field(gt=0)
    reason: str = Field(min_length=1)
    refund_amount: Optional[Decimal] = None


class TicketDecision(BaseModel):
    note: Optional[str] = None


class TicketReply(BaseModel):
    content: str = Field(min_length=1)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: Optional[str] = None


class ChatResumeRequest(BaseModel):
    """审批通过后，按 session_id 续跑流式。"""
    session_id: str = Field(min_length=1)


class ApprovalDecisionRequest(BaseModel):
    """Agent 审批门的结构化决定。"""
    gate_id: str = Field(min_length=1)
    decision: str = Field(pattern="^(approve|reject|abandon)$")
    note: Optional[str] = None


class BreakGlassRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=256)


class KnowledgeCreate(BaseModel):
    """知识库条目创建（admin）。"""
    source_id: str = Field(min_length=1, max_length=64)
    type: str = Field(pattern="^(product|faq|policy|review_insight|prompt_template)$")
    title: str = Field(min_length=1, max_length=256)
    collection: str = Field(min_length=1, max_length=64)
    source_path: Optional[str] = None


class ConfigSetRequest(BaseModel):
    """模型/Prompt 配置版本化写入（admin）。"""
    key: str = Field(min_length=1, max_length=128)
    value: Any = None
    note: Optional[str] = None


class VisionReviewRequest(BaseModel):
    corrections: dict = Field(default_factory=dict)
    note: Optional[str] = None
