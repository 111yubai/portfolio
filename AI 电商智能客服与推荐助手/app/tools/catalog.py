"""工具目录：声明全部工具并接真实业务实现（persona 白名单 deny by default）。

- 元数据（persona/call_limit/破坏性/描述/参数/返回）从 ``configs/tools.json`` 读，逻辑在代码里；
- persona 白名单是唯一来源：未在此声明 persona 的工具对任何 persona 都不可见；
- 破坏性工具（approve_refund / manage_product / manage_knowledge）走审批门。
"""
from __future__ import annotations

from sqlalchemy import select

from .config import register_from_config


# ---------- customer ----------

@register_from_config
def recommend_product(session, query, user=None, top_k=5):
    """推荐商品：按关键词匹配在售商品（销量降序）。"""
    from ..services import recommend_products
    items = recommend_products(session, query, int(top_k or 5))
    return {"items": [{"id": p.id, "sku": p.sku, "name": p.name, "price": str(p.price)} for p in items]}


@register_from_config
def chat(session, message, user=None):
    """售后问答（真实 LLM 生成 + 关键词兜底）。"""
    from ..services import chat_answer
    return chat_answer(message, session)


# ---------- agent ----------

@register_from_config
def handle_ticket(session, action, user=None, ticket_id=None):
    """处理工单：list 列出工单 / get 查单。"""
    from ..models import Ticket
    if action == "list":
        rows = session.execute(select(Ticket).order_by(Ticket.id).limit(20)).scalars().all()
        return {"status": "ok", "tickets": [
            {"ticket_id": t.ticket_id, "type": t.type.value, "status": t.status.value, "reason": t.reason}
            for t in rows]}
    if action == "get" and ticket_id:
        t = session.execute(select(Ticket).where(Ticket.ticket_id == ticket_id)).scalar_one_or_none()
        if t is None:
            return {"error": f"工单 {ticket_id} 不存在"}
        return {"status": "ok", "ticket": {
            "ticket_id": t.ticket_id, "type": t.type.value, "status": t.status.value, "reason": t.reason}}
    return {"error": f"未知 action：{action!r}（支持 list/get）"}


@register_from_config
def approve_refund(session, ticket_id, decision, user=None):
    """审批退款：approve 完成退款 / reject 打回。"""
    from ..services import decide_refund
    approver = {"sub": (user or {}).get("sub"), "role": (user or {}).get("role")}
    result = decide_refund(session, ticket_id, decision, approver)
    if not result.ok:
        return {"error": result.message}
    session.commit()
    return result.data


# ---------- admin ----------

@register_from_config
def manage_product(session, action, user=None, **kwargs):
    """管理商品：create / update / delete。"""
    from .. import crud
    from ..models import Product
    if action == "create":
        result = crud.create(session, Product, **_product_fields(kwargs))
    elif action in ("update", "delete"):
        pid = kwargs.pop("product_id", None)
        if pid is None:
            return {"error": f"{action} 需要 product_id"}
        if action == "update":
            result = crud.update(session, Product, pid, **_product_fields(kwargs))
        else:
            result = crud.delete(session, Product, pid)
    else:
        return {"error": f"未知 action：{action!r}（支持 create/update/delete）"}
    if not result.ok:
        return {"error": result.message}
    session.commit()
    return {"status": "ok"}


@register_from_config
def manage_knowledge(session, action, user=None, **kwargs):
    """管理知识库：add / list / delete。"""
    from .. import crud
    from ..models import KnowledgeSource
    if action == "add":
        result = crud.create(session, KnowledgeSource, **_knowledge_fields(kwargs))
    elif action == "list":
        rows = session.execute(select(KnowledgeSource).order_by(KnowledgeSource.id).limit(50)).scalars().all()
        return {"status": "ok", "sources": [
            {"source_id": k.source_id, "title": k.title, "type": k.type.value, "status": k.status.value}
            for k in rows]}
    elif action == "delete":
        sid = kwargs.pop("source_id", None)
        if sid is None:
            return {"error": "delete 需要 source_id"}
        existing = session.execute(
            select(KnowledgeSource).where(KnowledgeSource.source_id == sid)).scalar_one_or_none()
        if existing is None:
            return {"error": f"知识源 {sid} 不存在"}
        result = crud.delete(session, KnowledgeSource, existing.id)
    else:
        return {"error": f"未知 action：{action!r}（支持 add/list/delete）"}
    if not result.ok:
        return {"error": result.message}
    session.commit()
    return {"status": "ok"}


# ---------- 字段白名单（防 LLM 注入未知列） ----------

def _product_fields(data: dict) -> dict:
    return {k: v for k, v in (data or {}).items()
            if k in ("sku", "name", "description", "price", "original_price",
                     "stock_quantity", "category_id", "status", "tags")}


def _knowledge_fields(data: dict) -> dict:
    return {k: v for k, v in (data or {}).items()
            if k in ("source_id", "type", "title", "source_path", "collection", "status")}
