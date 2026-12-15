"""种子数据初始化（幂等：重复执行不报错、不重复插入）。

幂等策略：每张表按「自然唯一键」get-or-create（如 users.username、products.sku、
orders.order_no、tickets.ticket_id 等），已存在则跳过。
"""
from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Optional, Type

from sqlalchemy import select
from sqlalchemy.orm import Session

from .enums import (
    GateActionType,
    GateStatus,
    InteractionStatus,
    KnowledgeStatus,
    KnowledgeType,
    LogisticsStatus,
    MemoryType,
    MessageRole,
    OrderStatus,
    PaymentMethod,
    ProductStatus,
    ReviewSentiment,
    SessionStatus,
    TicketStatus,
    TicketType,
    UserRole,
)
from .models import (
    AgentMemory,
    AgentMessage,
    AgentSession,
    ApprovalGate,
    Base,
    CartItem,
    Category,
    KnowledgeSource,
    LLMInteraction,
    Order,
    OrderItem,
    Product,
    Review,
    Ticket,
    User,
)


def _get_or_create(session: Session, model: Type[Base], defaults: dict, **lookup: Any):
    obj = session.execute(select(model).filter_by(**lookup)).scalars().first()
    if obj is not None:
        return obj, False
    obj = model(**{**lookup, **defaults})
    session.add(obj)
    session.flush()
    return obj, True


def seed_all(session: Session) -> dict:
    """写入全套种子数据，返回各表 {表名: {created, skipped}}。"""
    stats: dict[str, dict[str, int]] = {}

    def note(model: Type[Base], created: bool) -> None:
        stats.setdefault(model.__tablename__, {"created": 0, "skipped": 0})
        stats[model.__tablename__]["created" if created else "skipped"] += 1

    # 1. users（演示账号统一密码 secret123，sha256 与 api.security.hash_password 一致）
    _pw = hashlib.sha256(b"secret123").hexdigest()
    admin, c = _get_or_create(session, User, {"password_hash": _pw, "role": UserRole.admin, "display_name": "管理员"}, username="admin"); note(User, c)
    agent, c = _get_or_create(session, User, {"password_hash": _pw, "role": UserRole.agent, "display_name": "客服小张"}, username="agent001"); note(User, c)
    alice, c = _get_or_create(session, User, {"password_hash": _pw, "role": UserRole.customer, "display_name": "Alice", "email": "alice@example.com"}, username="alice"); note(User, c)
    bob, c = _get_or_create(session, User, {"password_hash": _pw, "role": UserRole.customer, "display_name": "Bob", "email": "bob@example.com"}, username="bob"); note(User, c)
    carol, c = _get_or_create(session, User, {"password_hash": _pw, "role": UserRole.customer, "display_name": "Carol", "email": "carol@example.com"}, username="carol"); note(User, c)

    # 2. categories
    cats: dict[str, Category] = {}
    for slug, name in [
        ("electronics", "数码家电"),
        ("food", "食品生鲜"),
        ("home", "家居生活"),
        ("beauty", "美妆个护"),
        ("fashion", "服饰鞋包"),
        ("books", "图书文娱"),
    ]:
        obj, c = _get_or_create(session, Category, {"name": name}, slug=slug); note(Category, c)
        cats[slug] = obj

    # 3. products（sku 唯一；价格/库存/销量/tags 丰富，便于演示卡片流与图表）
    products: dict[str, Product] = {}
    _product_defs = [
        ("P1001", "electronics", "蓝牙降噪耳机", "199.00", 50, ["蓝牙", "降噪"], 1200),
        ("P1002", "electronics", "无线蓝牙耳机", "299.00", 0, ["蓝牙"], 0),
        ("P1003", "food", "每日坚果混合装", "49.90", 200, ["坚果", "花生"], 800),
        ("P1004", "electronics", "智能手表", "899.00", 30, ["智能", "穿戴"], 520),
        ("P1005", "electronics", "便携充电宝", "129.00", 100, ["充电", "便携"], 1500),
        ("P1006", "electronics", "机械键盘", "399.00", 25, ["键盘", "电竞"], 340),
        ("P1007", "food", "有机燕麦片", "39.90", 150, ["燕麦", "早餐"], 660),
        ("P1008", "food", "冷萃咖啡液", "59.00", 80, ["咖啡", "冷萃"], 900),
        ("P1009", "home", "纯棉四件套", "299.00", 40, ["床品", "纯棉"], 210),
        ("P1010", "home", "香薰蜡烛", "79.00", 60, ["香薰", "家居"], 430),
        ("P1011", "home", "保温杯", "99.00", 120, ["保温", "便携"], 780),
        ("P1012", "beauty", "保湿面霜", "199.00", 45, ["护肤", "保湿"], 610),
        ("P1013", "beauty", "防晒霜", "159.00", 70, ["防晒", "护肤"], 540),
        ("P1014", "fashion", "帆布鞋", "269.00", 35, ["帆布", "休闲"], 390),
        ("P1015", "fashion", "双肩背包", "199.00", 55, ["背包", "通勤"], 480),
        ("P1016", "books", "侦探小说全集", "128.00", 90, ["小说", "推理"], 260),
    ]
    for sku, cat, name, price, stock, tags, sales in _product_defs:
        obj, c = _get_or_create(session, Product, {
            "category_id": cats[cat].id, "name": name, "price": Decimal(price),
            "stock_quantity": stock, "tags": tags, "status": ProductStatus.on_sale,
            "sales_count": sales,
        }, sku=sku); note(Product, c)
        products[sku] = obj

    # 4. orders + order_items（覆盖多种订单/物流状态，分布在不同客户名下）
    def _mk_order(no: str, user: User, status: OrderStatus, items: list, pay: PaymentMethod,
                  logistics: LogisticsStatus, tracking: Optional[str] = None, txn: Optional[str] = None) -> Order:
        total = sum((p.price * q for p, q in items), Decimal("0"))
        obj, c = _get_or_create(session, Order, {
            "user_id": user.id, "status": status, "total_amount": total, "pay_amount": total,
            "payment_method": pay, "payment_txn_id": txn, "tracking_no": tracking,
            "logistics_company": "顺丰速运" if tracking else None,
            "logistics_status": logistics,
        }, order_no=no); note(Order, c)
        for p, q in items:
            oi, c = _get_or_create(session, OrderItem, {
                "product_id": p.id, "product_name": p.name, "unit_price": p.price,
                "quantity": q, "subtotal": p.price * q,
            }, order_id=obj.id, sku=p.sku); note(OrderItem, c)
        return obj

    order1 = _mk_order("o20261212001", alice, OrderStatus.delivered, [(products["P1001"], 1)],
                       PaymentMethod.wechat, LogisticsStatus.delivered, tracking="SF123456", txn="txn_001")
    order2 = _mk_order("o20261212002", alice, OrderStatus.shipped, [(products["P1007"], 2), (products["P1008"], 1)],
                       PaymentMethod.alipay, LogisticsStatus.in_transit, tracking="SF234567", txn="txn_002")
    order3 = _mk_order("o20261212003", alice, OrderStatus.paid, [(products["P1012"], 1)],
                       PaymentMethod.wechat, LogisticsStatus.not_shipped, txn="txn_003")
    order4 = _mk_order("o20261212004", bob, OrderStatus.delivered, [(products["P1004"], 1)],
                       PaymentMethod.card, LogisticsStatus.delivered, tracking="SF345678", txn="txn_004")
    order5 = _mk_order("o20261212005", bob, OrderStatus.refunding, [(products["P1014"], 1)],
                       PaymentMethod.wechat, LogisticsStatus.returning, tracking="SF456789", txn="txn_005")
    order6 = _mk_order("o20261212006", carol, OrderStatus.pending, [(products["P1010"], 2)],
                       PaymentMethod.none, LogisticsStatus.not_shipped, txn="txn_006")
    order7 = _mk_order("o20261212007", carol, OrderStatus.completed, [(products["P1006"], 1)],
                       PaymentMethod.alipay, LogisticsStatus.delivered, tracking="SF567890", txn="txn_007")
    order8 = _mk_order("o20261212008", carol, OrderStatus.cancelled, [(products["P1015"], 1)],
                       PaymentMethod.none, LogisticsStatus.not_shipped, txn="txn_008")

    # 5. cart_items（user_id + product_id 唯一）
    for user, prod, qty in [
        (alice, products["P1002"], 1),
        (alice, products["P1013"], 1),
        (alice, products["P1016"], 2),
        (bob, products["P1005"], 1),
    ]:
        _, c = _get_or_create(session, CartItem, {"quantity": qty}, user_id=user.id, product_id=prod.id); note(CartItem, c)

    # 6. reviews（按 order_id + user_id 幂等；覆盖不同评分/情感）
    _review_defs = [
        (order1, alice, products["P1001"], 5, "音质很棒，降噪效果好", ReviewSentiment.positive, [{"aspect": "音质", "polarity": "positive", "confidence": 0.9}]),
        (order2, alice, products["P1007"], 4, "燕麦很香，就是分量少了点", ReviewSentiment.positive, [{"aspect": "口感", "polarity": "positive", "confidence": 0.8}]),
        (order3, alice, products["P1012"], 5, "保湿效果好，不油腻", ReviewSentiment.positive, [{"aspect": "保湿", "polarity": "positive", "confidence": 0.9}]),
        (order4, bob, products["P1004"], 5, "功能全，续航给力", ReviewSentiment.positive, [{"aspect": "续航", "polarity": "positive", "confidence": 0.9}]),
        (order5, bob, products["P1014"], 3, "款式不错，但尺码偏大", ReviewSentiment.neutral, [{"aspect": "尺码", "polarity": "negative", "confidence": 0.7}]),
        (order6, carol, products["P1010"], 2, "香味太淡，和描述不符", ReviewSentiment.negative, [{"aspect": "香味", "polarity": "negative", "confidence": 0.8}]),
        (order7, carol, products["P1006"], 5, "手感好，灯效漂亮", ReviewSentiment.positive, [{"aspect": "手感", "polarity": "positive", "confidence": 0.9}]),
    ]
    for order, user, prod, rating, content, sentiment, aspects in _review_defs:
        _, c = _get_or_create(session, Review, {
            "product_id": prod.id, "rating": rating, "content": content,
            "sentiment": sentiment, "aspects_json": aspects,
        }, order_id=order.id, user_id=user.id); note(Review, c)

    # 7. tickets（覆盖多种类型/状态，多数指派给客服）
    _ticket_defs = [
        ("ticket_o20261212001_1", alice, order1, products["P1001"], TicketType.refund, TicketStatus.open, "想换货", Decimal("199.00")),
        ("ticket_o20261212004_1", bob, order4, products["P1004"], TicketType.refund, TicketStatus.open, "收到的手表有划痕，想退款", Decimal("899.00")),
        ("ticket_o20261212005_1", bob, order5, products["P1014"], TicketType.return_, TicketStatus.processing, "尺码偏大，想退货", None),
        ("ticket_o20261212002_1", alice, order2, products["P1007"], TicketType.exchange, TicketStatus.resolved, "想换成另一种口味", None),
        ("ticket_o20261212006_1", carol, order6, products["P1010"], TicketType.complaint, TicketStatus.waiting_customer, "香味太淡，希望补发", None),
        ("ticket_o20261212007_1", carol, order7, products["P1006"], TicketType.inquiry, TicketStatus.closed, "键盘背光怎么调节？", None),
    ]
    for tid, user, order, prod, ttype, tstatus, reason, refund in _ticket_defs:
        _, c = _get_or_create(session, Ticket, {
            "user_id": user.id, "order_id": order.id, "product_id": prod.id,
            "type": ttype, "status": tstatus, "reason": reason,
            "refund_amount": refund, "assigned_agent_id": agent.id,
        }, ticket_id=tid); note(Ticket, c)

    # 8. agent_sessions（给 alice 备几段历史对话，让会话侧栏不空）
    sess1, c = _get_or_create(session, AgentSession, {
        "user_id": alice.id, "status": SessionStatus.active, "capability": "recommend", "message_count": 1,
    }, session_id="sess_001"); note(AgentSession, c)
    sess2, c = _get_or_create(session, AgentSession, {
        "user_id": alice.id, "status": SessionStatus.active, "capability": "recommend", "message_count": 2,
    }, session_id="sess_002"); note(AgentSession, c)
    sess3, c = _get_or_create(session, AgentSession, {
        "user_id": alice.id, "status": SessionStatus.closed, "capability": "order", "message_count": 2,
    }, session_id="sess_003"); note(AgentSession, c)

    # 9. llm_interactions（先于 message，因 message 引用它）
    interaction, c = _get_or_create(session, LLMInteraction, {
        "session_id": sess1.id, "model": "claude-sonnet-5-5", "provider": "anthropic",
        "capability": "recommend", "status": InteractionStatus.success, "total_tokens": 120,
    }, interaction_id="inter_001"); note(LLMInteraction, c)

    # 10. agent_messages（session_id + seq 唯一）
    _message_defs = [
        (sess1, 1, MessageRole.user, "推荐一款耳机", interaction.id),
        (sess2, 0, MessageRole.user, "你好，想找一款通勤用的耳机", None),
        (sess2, 1, MessageRole.assistant, "为您推荐蓝牙降噪耳机（¥199），降噪好、续航长，适合通勤。", None),
        (sess3, 0, MessageRole.user, "我的订单到哪了？", None),
        (sess3, 1, MessageRole.assistant, "您的订单 o20261212001 已送达，运单号 SF123456。", None),
    ]
    for sess, seq, role, content, interaction_id in _message_defs:
        defaults = {"role": role, "content": content}
        if interaction_id is not None:
            defaults["llm_interaction_id"] = interaction_id
        _, c = _get_or_create(session, AgentMessage, defaults, session_id=sess.id, seq=seq); note(AgentMessage, c)

    # 11. agent_memories（用户偏好）
    _, c = _get_or_create(session, AgentMemory, {
        "memory_type": MemoryType.preference, "mem_value": {"allergy": ["花生"]},
        "summary": "用户对花生过敏", "importance": Decimal("0.90"),
    }, user_id=alice.id, mem_key="allergy"); note(AgentMemory, c)
    _, c = _get_or_create(session, AgentMemory, {
        "memory_type": MemoryType.preference, "mem_value": {"interest": ["数码", "智能穿戴"]},
        "summary": "偏好数码与智能穿戴产品", "importance": Decimal("0.70"),
    }, user_id=bob.id, mem_key="interest"); note(AgentMemory, c)

    # 12. approval_gates
    gate, c = _get_or_create(session, ApprovalGate, {
        "ticket_id": "ticket_o20261212001_1", "order_id": order1.id, "user_id": alice.id,
        "action_type": GateActionType.refund, "payload": {"order_no": order1.order_no, "refund_amount": 199.00},
        "status": GateStatus.pending, "requested_by": agent.id,
    }, gate_id="gate_001"); note(ApprovalGate, c)

    # 13. knowledge_sources
    for source_id, ktype, title, collection in [
        ("src_product", KnowledgeType.product, "商品知识", "product_knowledge"),
        ("src_faq", KnowledgeType.faq, "FAQ 知识", "faq_knowledge"),
        ("src_policy", KnowledgeType.policy, "售后政策", "policy_knowledge"),
    ]:
        _, c = _get_or_create(session, KnowledgeSource, {
            "type": ktype, "title": title, "collection": collection, "status": KnowledgeStatus.pending,
        }, source_id=source_id); note(KnowledgeSource, c)

    return stats


if __name__ == "__main__":
    from .db import init_db, session_scope

    init_db()
    with session_scope() as s:
        stats = seed_all(s)
    print("种子数据已写入：", stats)
