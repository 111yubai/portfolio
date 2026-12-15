"""枚举字典（与 schema.sql 的 ENUM 值一一对应，写全，禁止自由字符串）。

所有枚举继承 ``str, Enum``：成员值即入库字符串，可直接参与 JSON 序列化与比较。
"""
from __future__ import annotations

from enum import Enum


class UserRole(str, Enum):
    customer = "customer"
    agent = "agent"
    admin = "admin"


class UserStatus(str, Enum):
    active = "active"
    disabled = "disabled"
    deleted = "deleted"


class ProductStatus(str, Enum):
    on_sale = "on_sale"
    off_sale = "off_sale"
    deleted = "deleted"


class OrderStatus(str, Enum):
    pending = "pending"
    paid = "paid"
    shipped = "shipped"
    delivered = "delivered"
    refunding = "refunding"
    cancelled = "cancelled"
    completed = "completed"


class PreRefundStatus(str, Enum):
    paid = "paid"
    shipped = "shipped"
    delivered = "delivered"


class PaymentMethod(str, Enum):
    alipay = "alipay"
    wechat = "wechat"
    card = "card"
    cod = "cod"
    none = "none"


class LogisticsStatus(str, Enum):
    not_shipped = "not_shipped"
    in_transit = "in_transit"
    out_for_delivery = "out_for_delivery"
    delivered = "delivered"
    returning = "returning"
    returned = "returned"
    exception = "exception"


class ReviewSentiment(str, Enum):
    positive = "positive"
    neutral = "neutral"
    negative = "negative"
    mixed = "mixed"


class ReviewStatus(str, Enum):
    pending = "pending"
    published = "published"
    hidden = "hidden"
    deleted = "deleted"


class TicketType(str, Enum):
    refund = "refund"
    return_ = "return"  # 成员名避开 Python 关键字，入库值仍为 "return"
    exchange = "exchange"
    complaint = "complaint"
    inquiry = "inquiry"


class TicketStatus(str, Enum):
    open = "open"
    processing = "processing"
    waiting_customer = "waiting_customer"
    resolved = "resolved"
    closed = "closed"
    rejected = "rejected"


class SessionChannel(str, Enum):
    web = "web"
    app = "app"
    wechat = "wechat"
    phone = "phone"


class SessionStatus(str, Enum):
    active = "active"
    paused = "paused"
    closed = "closed"
    expired = "expired"
    handoff = "handoff"


class MessageRole(str, Enum):
    system = "system"
    user = "user"
    assistant = "assistant"
    tool = "tool"


class MemoryType(str, Enum):
    preference = "preference"
    fact = "fact"
    event = "event"
    constraint = "constraint"


class GateActionType(str, Enum):
    refund = "refund"
    cancel_order = "cancel_order"
    return_exchange = "return_exchange"
    address_change = "address_change"
    price_adjustment = "price_adjustment"
    manual_override = "manual_override"


class GateStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    expired = "expired"
    cancelled = "cancelled"


class InteractionStatus(str, Enum):
    success = "success"
    error = "error"
    timeout = "timeout"
    cancelled = "cancelled"
    rate_limited = "rate_limited"


class KnowledgeType(str, Enum):
    product = "product"
    faq = "faq"
    policy = "policy"
    review_insight = "review_insight"
    prompt_template = "prompt_template"


class KnowledgeStatus(str, Enum):
    pending = "pending"
    embedded = "embedded"
    failed = "failed"
    disabled = "disabled"


class NodeType(str, Enum):
    """知识图谱节点类型。"""
    product = "product"
    category = "category"
    attribute = "attribute"


class RelationType(str, Enum):
    """知识图谱关系类型。"""
    belongs_to = "belongs_to"  # 商品 → 类目
    related = "related"        # 商品 ↔ 商品（相关）
    substitute = "substitute"  # 商品 ↔ 商品（替代）


class TransferAction(str, Enum):
    """数据导入/导出操作类型（审计日志用）。"""
    import_products = "import_products"
    export_orders = "export_orders"
    export_products = "export_products"


class TransferStatus(str, Enum):
    """导入/导出结果状态。"""
    success = "success"
    partial = "partial"
    failed = "failed"


class SecurityAction(str, Enum):
    """安全/敏感操作审计事件类型。"""
    login = "login"
    register = "register"
    refresh = "refresh"
    refund_initiate = "refund_initiate"
    refund_approve = "refund_approve"
    product_delete = "product_delete"
    product_update = "product_update"
    ticket_escalate = "ticket_escalate"
    ticket_handle = "ticket_handle"
    break_glass_open = "break_glass_open"
    break_glass_use = "break_glass_use"
    break_glass_revoke = "break_glass_revoke"


class TaskStatus(str, Enum):
    """后台异步任务状态。"""
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"


class SchedulerRunStatus(str, Enum):
    """定时任务执行结果。"""
    success = "success"
    failed = "failed"

