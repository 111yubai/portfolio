"""种子数据测试：幂等（重复初始化不报错、不重复插入）。"""
from __future__ import annotations

from sqlalchemy import func, select

from app import seed
from app.models import (
    AgentMemory,
    AgentMessage,
    AgentSession,
    ApprovalGate,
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

MODELS = [
    User, Category, Product, Order, OrderItem, CartItem, Review,
    Ticket, AgentSession, AgentMessage, AgentMemory, ApprovalGate,
    LLMInteraction, KnowledgeSource,
]


def _counts(session) -> dict:
    return {
        m.__tablename__: session.execute(select(func.count()).select_from(m)).scalar_one()
        for m in MODELS
    }


def test_seed_idempotent(session):
    stats1 = seed.seed_all(session)
    session.commit()
    c1 = _counts(session)

    # 首次必须写入数据
    assert sum(stats1[t]["created"] for t in stats1) > 0

    # 第二次：全部 skipped，行数不变
    stats2 = seed.seed_all(session)
    session.commit()
    c2 = _counts(session)

    assert all(stats2[t]["created"] == 0 for t in stats2)
    assert c1 == c2

    # 抽查关键表行数符合种子定义
    assert c1["users"] == 5
    assert c1["products"] == 16
    assert c1["orders"] == 8
    assert c1["tickets"] == 6
