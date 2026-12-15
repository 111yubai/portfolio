"""14 张表的 SQLAlchemy 2.x 模型（每张表一个模型类）。

级联删除策略（ondelete，与 schema.sql 一致）：
- CASCADE：order_items←orders、cart_items←users/products、agent_messages←agent_sessions、
           approval_gates←agent_sessions、agent_sessions←users、agent_memories←users
- SET NULL：agent_messages.llm_interaction_id、llm_interactions.session_id、
            tickets.assigned_agent_id、approval_gates.approved_by
- RESTRICT（默认 NO ACTION）：其余全部（删父前必须先删子）

无多对多关系（全为一对多 / 多对一，均以 ForeignKey 显式声明）。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .enums import (
    GateActionType,
    GateStatus,
    InteractionStatus,
    KnowledgeStatus,
    KnowledgeType,
    LogisticsStatus,
    MemoryType,
    MessageRole,
    NodeType,
    OrderStatus,
    PaymentMethod,
    PreRefundStatus,
    ProductStatus,
    RelationType,
    ReviewSentiment,
    ReviewStatus,
    SchedulerRunStatus,
    SecurityAction,
    SessionChannel,
    SessionStatus,
    TicketStatus,
    TicketType,
    TaskStatus,
    TransferAction,
    TransferStatus,
    UserRole,
    UserStatus,
)


class Base(DeclarativeBase):
    pass


# 主键/外键整型：SQLite 用 INTEGER（rowid 自增才生效），MySQL 用 BIGINT
BIGINT = BigInteger().with_variant(Integer, "sqlite")


def _enum(enum_cls, constraint_name: str) -> Enum:
    """非原生 ENUM：在 SQLite/MySQL 均生成 CHECK 约束，禁止自由字符串。

    values_callable 强制使用成员 .value（而非成员名）作为入库值，
    保证 TicketType.return_ 入库值为 'return'（与 schema.sql 一致）。
    """
    return Enum(
        enum_cls,
        name=constraint_name,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda e: [m.value for m in e],
    )


# ============================================================================
# ① 业务实体表
# ============================================================================

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(128), unique=True)
    phone: Mapped[Optional[str]] = mapped_column(String(32))
    role: Mapped[UserRole] = mapped_column(_enum(UserRole, "chk_users_role"), nullable=False, server_default="customer")
    display_name: Mapped[Optional[str]] = mapped_column(String(128))
    avatar_url: Mapped[Optional[str]] = mapped_column(String(512))
    status: Mapped[UserStatus] = mapped_column(_enum(UserStatus, "chk_users_status"), nullable=False, server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    orders: Mapped[List["Order"]] = relationship(back_populates="user")
    cart_items: Mapped[List["CartItem"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    reviews: Mapped[List["Review"]] = relationship(back_populates="user")
    tickets: Mapped[List["Ticket"]] = relationship(back_populates="user", foreign_keys="Ticket.user_id")
    assigned_tickets: Mapped[List["Ticket"]] = relationship(back_populates="assigned_agent", foreign_keys="Ticket.assigned_agent_id")
    sessions: Mapped[List["AgentSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    memories: Mapped[List["AgentMemory"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    requested_gates: Mapped[List["ApprovalGate"]] = relationship(back_populates="requested_by_user", foreign_keys="ApprovalGate.requested_by")
    approved_gates: Mapped[List["ApprovalGate"]] = relationship(back_populates="approved_by_user", foreign_keys="ApprovalGate.approved_by")
    notifications: Mapped[List["Notification"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    parent_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("categories.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    slug: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    parent: Mapped[Optional["Category"]] = relationship(remote_side="Category.id", back_populates="children")
    children: Mapped[List["Category"]] = relationship(back_populates="parent")
    products: Mapped[List["Product"]] = relationship(back_populates="category")


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    category_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    original_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    sku: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    tags: Mapped[Any] = mapped_column(JSON, nullable=False, default=list)
    specs: Mapped[Optional[Any]] = mapped_column(JSON)
    images: Mapped[Any] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[ProductStatus] = mapped_column(_enum(ProductStatus, "chk_products_status"), nullable=False, server_default="off_sale")
    rating_avg: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False, server_default="0.0")
    sales_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    vector_id: Mapped[Optional[str]] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    category: Mapped[Category] = relationship(back_populates="products")
    order_items: Mapped[List["OrderItem"]] = relationship(back_populates="product")
    cart_items: Mapped[List["CartItem"]] = relationship(back_populates="product")
    reviews: Mapped[List["Review"]] = relationship(back_populates="product")
    tickets: Mapped[List["Ticket"]] = relationship(back_populates="product")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    status: Mapped[OrderStatus] = mapped_column(_enum(OrderStatus, "chk_orders_status"), nullable=False, server_default="pending", index=True)
    pre_refund_status: Mapped[Optional[PreRefundStatus]] = mapped_column(_enum(PreRefundStatus, "chk_orders_pre_refund_status"))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, server_default="0.00")
    pay_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, server_default="0.00")
    payment_method: Mapped[PaymentMethod] = mapped_column(_enum(PaymentMethod, "chk_orders_payment_method"), nullable=False, server_default="none")
    payment_txn_id: Mapped[Optional[str]] = mapped_column(String(64), unique=True)
    logistics_company: Mapped[Optional[str]] = mapped_column(String(64))
    tracking_no: Mapped[Optional[str]] = mapped_column(String(64))
    logistics_status: Mapped[LogisticsStatus] = mapped_column(_enum(LogisticsStatus, "chk_orders_logistics_status"), nullable=False, server_default="not_shipped")
    receiver_name: Mapped[Optional[str]] = mapped_column(String(64))
    receiver_phone: Mapped[Optional[str]] = mapped_column(String(32))
    receiver_address: Mapped[Optional[str]] = mapped_column(String(512))
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    shipped_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    remark: Mapped[Optional[str]] = mapped_column(Text)
    extra: Mapped[Optional[Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    user: Mapped[User] = relationship(back_populates="orders")
    items: Mapped[List["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    tickets: Mapped[List["Ticket"]] = relationship(back_populates="order")
    reviews: Mapped[List["Review"]] = relationship(back_populates="order")
    gates: Mapped[List["ApprovalGate"]] = relationship(back_populates="order")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (UniqueConstraint("order_id", "sku", name="uq_order_items_sku"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(256), nullable=False)
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    order: Mapped[Order] = relationship(back_populates="items")
    product: Mapped[Product] = relationship(back_populates="order_items")
    tickets: Mapped[List["Ticket"]] = relationship(back_populates="order_item")


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("user_id", "product_id", name="uq_cart_items"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    selected: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    user: Mapped[User] = relationship(back_populates="cart_items")
    product: Mapped[Product] = relationship(back_populates="cart_items")


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5", name="chk_reviews_rating"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    order_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    product_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False, server_default="5")
    content: Mapped[Optional[str]] = mapped_column(Text)
    images: Mapped[Optional[Any]] = mapped_column(JSON)
    aspects_json: Mapped[Optional[Any]] = mapped_column(JSON)
    sentiment: Mapped[Optional[ReviewSentiment]] = mapped_column(_enum(ReviewSentiment, "chk_reviews_sentiment"))
    status: Mapped[ReviewStatus] = mapped_column(_enum(ReviewStatus, "chk_reviews_status"), nullable=False, server_default="published")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    order: Mapped[Optional[Order]] = relationship(back_populates="reviews")
    product: Mapped[Product] = relationship(back_populates="reviews")
    user: Mapped[User] = relationship(back_populates="reviews")


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # 幂等键
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    order_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    order_item_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("order_items.id", ondelete="RESTRICT"), index=True)
    product_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    type: Mapped[TicketType] = mapped_column(_enum(TicketType, "chk_tickets_type"), nullable=False, server_default="inquiry")
    status: Mapped[TicketStatus] = mapped_column(_enum(TicketStatus, "chk_tickets_status"), nullable=False, server_default="open", index=True)
    reason: Mapped[Optional[str]] = mapped_column(String(256))
    description: Mapped[Optional[str]] = mapped_column(Text)
    images: Mapped[Optional[Any]] = mapped_column(JSON)
    refund_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    resolution: Mapped[Optional[str]] = mapped_column(Text)
    attributes: Mapped[Optional[Any]] = mapped_column(JSON)
    assigned_agent_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    user: Mapped[User] = relationship(back_populates="tickets", foreign_keys=[user_id])
    assigned_agent: Mapped[Optional[User]] = relationship(back_populates="assigned_tickets", foreign_keys=[assigned_agent_id])
    order: Mapped[Optional[Order]] = relationship(back_populates="tickets")
    order_item: Mapped[Optional[OrderItem]] = relationship(back_populates="tickets")
    product: Mapped[Optional[Product]] = relationship(back_populates="tickets")


# ============================================================================
# ② Agent 状态表
# ============================================================================

class AgentSession(Base):
    __tablename__ = "agent_sessions"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # 幂等键
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    channel: Mapped[SessionChannel] = mapped_column(_enum(SessionChannel, "chk_agent_sessions_channel"), nullable=False, server_default="web")
    capability: Mapped[Optional[str]] = mapped_column(String(32))
    status: Mapped[SessionStatus] = mapped_column(_enum(SessionStatus, "chk_agent_sessions_status"), nullable=False, server_default="active", index=True)
    summary: Mapped[Optional[str]] = mapped_column(Text)
    context_json: Mapped[Optional[Any]] = mapped_column(JSON)
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime)

    user: Mapped[User] = relationship(back_populates="sessions")
    messages: Mapped[List["AgentMessage"]] = relationship(back_populates="session", cascade="all, delete-orphan")
    gates: Mapped[List["ApprovalGate"]] = relationship(back_populates="session", cascade="all, delete-orphan")
    llm_interactions: Mapped[List["LLMInteraction"]] = relationship(back_populates="session")


class AgentMessage(Base):
    __tablename__ = "agent_messages"
    __table_args__ = (UniqueConstraint("session_id", "seq", name="uq_agent_messages_seq"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[MessageRole] = mapped_column(_enum(MessageRole, "chk_agent_messages_role"), nullable=False)
    content: Mapped[Optional[str]] = mapped_column(Text)
    content_json: Mapped[Optional[Any]] = mapped_column(JSON)
    tool_name: Mapped[Optional[str]] = mapped_column(String(64))
    tool_args: Mapped[Optional[Any]] = mapped_column(JSON)
    llm_interaction_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("llm_interactions.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    session: Mapped[AgentSession] = relationship(back_populates="messages")
    llm_interaction: Mapped[Optional["LLMInteraction"]] = relationship(back_populates="messages")


class AgentMemory(Base):
    __tablename__ = "agent_memories"
    __table_args__ = (UniqueConstraint("user_id", "mem_key", name="uq_agent_memories"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    memory_type: Mapped[MemoryType] = mapped_column(_enum(MemoryType, "chk_agent_memories_type"), nullable=False, server_default="fact")
    mem_key: Mapped[str] = mapped_column(String(128), nullable=False)
    mem_value: Mapped[Any] = mapped_column(JSON, nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text)
    importance: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, server_default="0.50")
    embedding_id: Mapped[Optional[str]] = mapped_column(String(64))
    last_accessed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    user: Mapped[User] = relationship(back_populates="memories")


class PlanRun(Base):
    """多步任务计划（Plan Run）：goal + steps[]，状态机落库，跨回合/重启存活。"""
    __tablename__ = "plan_runs"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    plan_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # 幂等键
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    steps: Mapped[Any] = mapped_column(JSON, nullable=False)  # [{"step","skill","description"}]
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="running", index=True)
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error: Mapped[Optional[str]] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class ConfigVersion(Base):
    """配置/Prompt 版本快照：语义化版本 + 每次变更留快照 + 审计（谁/何时/改了什么）。"""
    __tablename__ = "config_versions"
    __table_args__ = (UniqueConstraint("config_key", "version", name="uq_config_versions"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    config_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    changed_by: Mapped[Optional[str]] = mapped_column(String(64))
    change_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class Notification(Base):
    """站内收件箱通知：幂等键 = (event_id, user_id)，未读/已读状态。"""
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("event_id", "user_id", name="uq_notifications_event_user"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False, server_default="")
    content: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="unread")  # unread / read
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="notifications")


class WarningLog(Base):
    """规则预警记录：幂等键 (product_id, rule_key, warn_date)，open/closed 可处理。"""
    __tablename__ = "warning_logs"
    __table_args__ = (UniqueConstraint("product_id", "rule_key", "warn_date", name="uq_warning_logs"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    warning_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    product_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    rule_key: Mapped[str] = mapped_column(String(32), nullable=False)  # stock / negative_rate / refund_rate
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    basis: Mapped[str] = mapped_column(Text, nullable=False)  # 哪个指标超阈值
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")  # open / closed
    notify_status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")  # pending/sent/failed
    warn_date: Mapped[str] = mapped_column(String(16), nullable=False)  # YYYY-MM-DD
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class IntegrationEvent(Base):
    """第三方集成审计 + 幂等记录：event_key 唯一，重复回调不重复入库。"""
    __tablename__ = "integration_events"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    event_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)  # 幂等键
    source: Mapped[str] = mapped_column(String(32), nullable=False)  # payment / logistics
    operation: Mapped[str] = mapped_column(String(64), nullable=False)  # create_payment / callback
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # ok / degraded / duplicate / failed
    detail: Mapped[Optional[Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


class ApprovalGate(Base):
    __tablename__ = "approval_gates"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    gate_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # 幂等键
    session_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("agent_sessions.id", ondelete="CASCADE"), index=True)
    ticket_id: Mapped[Optional[str]] = mapped_column(String(64))
    order_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("orders.id", ondelete="RESTRICT"), index=True)
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    action_type: Mapped[GateActionType] = mapped_column(_enum(GateActionType, "chk_approval_gates_action_type"), nullable=False)
    payload: Mapped[Any] = mapped_column(JSON, nullable=False)
    status: Mapped[GateStatus] = mapped_column(_enum(GateStatus, "chk_approval_gates_status"), nullable=False, server_default="pending", index=True)
    requested_by: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    approved_by: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    approver_role: Mapped[Optional[UserRole]] = mapped_column(_enum(UserRole, "chk_approval_gates_approver_role"))
    approval_note: Mapped[Optional[str]] = mapped_column(Text)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    session: Mapped[Optional[AgentSession]] = relationship(back_populates="gates")
    order: Mapped[Optional[Order]] = relationship(back_populates="gates")
    user: Mapped[User] = relationship(foreign_keys=[user_id])
    requested_by_user: Mapped[User] = relationship(back_populates="requested_gates", foreign_keys=[requested_by])
    approved_by_user: Mapped[Optional[User]] = relationship(back_populates="approved_gates", foreign_keys=[approved_by])


# ============================================================================
# ③ LLM 交互审计表（只追加）
# ============================================================================

class LLMInteraction(Base):
    __tablename__ = "llm_interactions"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    interaction_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # 幂等键
    trace_id: Mapped[Optional[str]] = mapped_column(String(64))
    session_id: Mapped[Optional[int]] = mapped_column(BIGINT, ForeignKey("agent_sessions.id", ondelete="SET NULL"), index=True)
    agent_id: Mapped[Optional[str]] = mapped_column(String(64))
    capability: Mapped[Optional[str]] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, server_default="anthropic")
    prompt_template_version: Mapped[Optional[str]] = mapped_column(String(32))
    prompt_text: Mapped[Optional[str]] = mapped_column(Text)
    response_text: Mapped[Optional[str]] = mapped_column(Text)
    response_json: Mapped[Optional[Any]] = mapped_column(JSON)
    tool_calls: Mapped[Optional[Any]] = mapped_column(JSON)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, server_default="0.000000")
    finish_reason: Mapped[Optional[str]] = mapped_column(String(32))
    status: Mapped[InteractionStatus] = mapped_column(_enum(InteractionStatus, "chk_llm_interactions_status"), nullable=False, server_default="success")
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), index=True)

    session: Mapped[Optional[AgentSession]] = relationship(back_populates="llm_interactions")
    messages: Mapped[List[AgentMessage]] = relationship(back_populates="llm_interaction")


# ============================================================================
# ④ 配置知识表（目录）
# ============================================================================

class KnowledgeSource(Base):
    __tablename__ = "knowledge_sources"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    type: Mapped[KnowledgeType] = mapped_column(_enum(KnowledgeType, "chk_knowledge_sources_type"), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    source_path: Mapped[Optional[str]] = mapped_column(String(512))
    collection: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    status: Mapped[KnowledgeStatus] = mapped_column(_enum(KnowledgeStatus, "chk_knowledge_sources_status"), nullable=False, server_default="pending", index=True)
    checksum: Mapped[Optional[str]] = mapped_column(String(64))
    embedding_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


# ============================================================================
# ⑤ 知识图谱（关系表存储，Neo4j 可选）
# ============================================================================

class GraphNode(Base):
    __tablename__ = "graph_nodes"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    node_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    node_type: Mapped[NodeType] = mapped_column(_enum(NodeType, "chk_graph_nodes_type"), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(256), nullable=False)
    external_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    properties: Mapped[Optional[Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    outgoing: Mapped[List["GraphEdge"]] = relationship(
        back_populates="source_node", foreign_keys="GraphEdge.source_id", cascade="all, delete-orphan"
    )
    incoming: Mapped[List["GraphEdge"]] = relationship(
        back_populates="target_node", foreign_keys="GraphEdge.target_id", cascade="all, delete-orphan"
    )


class GraphEdge(Base):
    __tablename__ = "graph_edges"
    __table_args__ = (UniqueConstraint("source_id", "target_id", "relation_type", name="uq_graph_edges"),)

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    target_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    relation_type: Mapped[RelationType] = mapped_column(_enum(RelationType, "chk_graph_edges_relation_type"), nullable=False, index=True)
    properties: Mapped[Optional[Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    source_node: Mapped[GraphNode] = relationship(back_populates="outgoing", foreign_keys=[source_id])
    target_node: Mapped[GraphNode] = relationship(back_populates="incoming", foreign_keys=[target_id])


# ============================================================================
# ⑥ 导入/导出审计日志（只追加）
# ============================================================================

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    action: Mapped[TransferAction] = mapped_column(_enum(TransferAction, "chk_audit_logs_action"), nullable=False, index=True)
    entity: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[TransferStatus] = mapped_column(_enum(TransferStatus, "chk_audit_logs_status"), nullable=False, server_default="success")
    operator: Mapped[Optional[str]] = mapped_column(String(64))
    detail: Mapped[Optional[Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), index=True)


# ============================================================================
# ⑦ 安全/敏感操作审计日志（只追加，快照式，不 FK 用户）
# ============================================================================

class SecurityEvent(Base):
    __tablename__ = "security_events"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    action: Mapped[SecurityAction] = mapped_column(_enum(SecurityAction, "chk_security_events_action"), nullable=False, index=True)
    operator_id: Mapped[Optional[int]] = mapped_column(BIGINT, index=True)
    operator_role: Mapped[Optional[str]] = mapped_column(String(32))
    resource: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[Optional[str]] = mapped_column(String(64))
    detail: Mapped[Optional[Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), index=True)


# ============================================================================
# ⑧ 后台异步任务表（幂等键 + 状态 + 重试）
# ============================================================================

class TaskRecord(Base):
    __tablename__ = "task_records"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    task_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[TaskStatus] = mapped_column(_enum(TaskStatus, "chk_task_records_status"), nullable=False, server_default="pending", index=True)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    payload: Mapped[Optional[Any]] = mapped_column(JSON)
    result: Mapped[Optional[Any]] = mapped_column(JSON)
    error: Mapped[Optional[str]] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


# ============================================================================
# ⑨ 定时任务执行记录（幂等键去重）
# ============================================================================

class SchedulerRun(Base):
    __tablename__ = "scheduler_runs"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    job_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[SchedulerRunStatus] = mapped_column(_enum(SchedulerRunStatus, "chk_scheduler_runs_status"), nullable=False, server_default="success")
    error: Mapped[Optional[str]] = mapped_column(Text)
    ran_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())


# ============================================================================
# ⑩ 临时提权（break-glass）授权记录
# ============================================================================

class BreakGlassGrant(Base):
    __tablename__ = "break_glass_grants"

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BIGINT, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(256), nullable=False)
    granted_by: Mapped[Optional[int]] = mapped_column(BIGINT)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
