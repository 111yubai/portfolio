"""售后问答测试：真实 LLM 生成 + 关键词兜底 + 推荐 LLM 降级。"""
from __future__ import annotations

from decimal import Decimal

from app.enums import ProductStatus
from app.llm import LLMError
from app.models import Category, Product
from app.services import agent as agent_mod
from app.services import chat_answer, recommend_with_llm


class _FakeResult:
    def __init__(self, text):
        self.text = text


def test_chat_answer_uses_llm(monkeypatch):
    monkeypatch.setattr(agent_mod, "generate_text",
                        lambda *a, **k: _FakeResult("您好，退款请走工单。"))
    assert chat_answer("怎么退款")["answer"] == "您好，退款请走工单。"


def test_chat_answer_fallback_on_llm_error(monkeypatch):
    def boom(*a, **k):
        raise LLMError("未配置 API key")
    monkeypatch.setattr(agent_mod, "generate_text", boom)
    assert "退款" in chat_answer("怎么退款")["answer"]  # 关键词兜底


def test_chat_answer_fallback_logistics(monkeypatch):
    monkeypatch.setattr(agent_mod, "generate_text", lambda *a, **k: None)
    assert "物流" in chat_answer("查物流进度")["answer"]


def test_chat_answer_llm_empty_falls_back(monkeypatch):
    monkeypatch.setattr(agent_mod, "generate_text", lambda *a, **k: _FakeResult(""))
    assert "已收到您的问题" in chat_answer("随便问问")["answer"]


def test_chat_answer_rag_hits_faq():
    """命中 FAQ → 返回带引用的回答。"""
    r = chat_answer("怎么退款")
    assert "faq_refund" in r["sources"]
    assert "退款" in r["answer"]


def test_chat_answer_no_faq_hit():
    """无 FAQ 命中 → 不带引用，走关键词/LLM 兜底。"""
    r = chat_answer("今天天气怎么样")
    assert r["sources"] == []


def test_chat_answer_records_llm_audit(session, monkeypatch):
    """LLM 调用（含失败）落 llm_interactions 审计表。"""
    from sqlalchemy import select

    from app.models import LLMInteraction

    def boom(*a, **k):
        raise LLMError("no key")
    monkeypatch.setattr(agent_mod, "generate_text", boom)

    chat_answer("怎么退款", session)
    rows = session.execute(select(LLMInteraction)).scalars().all()
    assert len(rows) == 1
    assert rows[0].status.value == "error"


def test_recommend_with_llm_falls_back_keyword(session):
    """无 LLM key → 推荐降级为关键词匹配，结构含 items/excluded/method。"""
    cat = Category(name="数码", slug="elec")
    session.add(cat)
    session.commit()
    p = Product(sku="P1", name="蓝牙耳机", price=Decimal("199.00"), category_id=cat.id,
                stock_quantity=10, status=ProductStatus.on_sale)
    session.add(p)
    session.commit()

    r = recommend_with_llm(session, "蓝牙")
    assert r["method"] == "keyword"
    assert r["items"][0]["name"] == "蓝牙耳机"
    assert "excluded" in r and r["excluded"] == []
