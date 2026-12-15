"""推荐与售后问答（SSE 数据源）。

- ``recommend_products``：DB 关键词匹配（真实数据）；
- ``chat_answer``：真实 LLM 生成售后回答，未配置 API key / 调用失败时降级关键词兜底。
"""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config_loader import load_prompts
from ..llm import LLMError, generate_text
from ..llm.audit import record_llm_interaction
from ..models import Product
from .knowledge import retrieve_knowledge

CHAT_SYSTEM_PROMPT: str = load_prompts()["chat_system_prompt"]


def recommend_products(session: Session, query: str, top_k: int = 5) -> List[Product]:
    """按关键词匹配商品名（精确包含 + 中文 2-gram 兜底），空查询回退热门（销量降序）。"""
    q = (query or "").strip()
    base = select(Product).where(Product.stock_quantity > 0)
    if not q:
        return session.execute(base.order_by(Product.sales_count.desc()).limit(top_k)).scalars().all()
    # 精确 + 2-gram 分片，避免「蓝牙耳机」匹配不到「蓝牙降噪耳机」
    tokens = {q}
    if len(q) >= 2:
        tokens |= {q[i:i + 2] for i in range(len(q) - 1)}
    return session.execute(
        base.where(or_(*[Product.name.contains(t) for t in tokens]))
        .order_by(Product.sales_count.desc()).limit(top_k)
    ).scalars().all()


def chat_answer(message: str, session: Optional[Session] = None) -> dict:
    """售后问答：RAG 跨集合召回（FAQ/政策/商品）→ LLM 基于检索生成（带引用）；无命中/失败降级关键词兜底。"""
    text = (message or "").strip()
    hits = retrieve_knowledge(text, top_k=5, db=session)
    if hits:
        # 有知识命中：LLM 基于检索文档生成（带引用）；LLM 失败直接用检索原文
        answer = _llm_answer_with_context(text, hits, session)
        if answer is None:
            answer = hits[0]["text"]
        return {"answer": answer, "sources": [h["source"] for h in hits]}

    answer = _llm_answer(text, session) or _keyword_answer(text)
    return {"answer": answer, "sources": []}


def _llm_answer_with_context(text: str, hits: list, session: Optional[Session] = None) -> Optional[str]:
    """基于检索到的知识上下文，用 LLM 生成带引用的回答（并落审计）。"""
    context = "\n".join(f"- {h['text']}（来源：{h['source']}）" for h in hits)
    prompt = f"{CHAT_SYSTEM_PROMPT}\n参考知识：\n{context}\n用户：{text}\n客服："
    try:
        result = generate_text(prompt, temperature=0.3, max_tokens=200)
        answer = (getattr(result, "text", "") or "").strip()
        _audit_llm(session, text, answer, result)
        return answer or None
    except (LLMError, Exception) as e:  # noqa: BLE001 —— LLM 不可用 → 交 FAQ 原文兜底
        _audit_llm(session, text, "", None, error=str(e))
        return None


def recommend_with_llm(session: Session, query: str, top_k: int = 5,
                       user_profile: Optional[dict] = None) -> dict:
    """商品推荐：LLM 结构化输出（含推荐理由 + 剔除列表 + 一致性校验）；失败降级关键词匹配。

    返回 ``{"items": [...], "excluded": [...], "method": "llm"|"keyword"|"empty"}``。
    items 元素含 id/sku/name/price（+ LLM 模式下的 score/reason/matched_tags）。
    """
    candidates = recommend_products(session, query, top_k=top_k)
    if not candidates:
        return {"items": [], "excluded": [], "method": "empty"}

    # 候选 → LLM 需要的 product_json 结构（product_id/name/price/stock/tags）
    products = [
        {"product_id": str(p.id), "name": p.name, "price": float(p.price),
         "stock": int(p.stock_quantity), "tags": list(p.tags or [])}
        for p in candidates
    ]
    meta = {str(p.id): p for p in candidates}

    from ..llm import generate_text
    from ..recommend import run_recommend

    def _llm_call(prompt: str, **kwargs) -> str:
        return generate_text(prompt, **kwargs).text

    try:
        result = run_recommend(user_profile or {}, products, query, _llm_call)
    except Exception:  # noqa: BLE001 —— 全 provider 失败等硬失败
        result = None

    if result is not None and result.ok:
        items = []
        for r in result.data.get("recommendations", []):
            p = meta.get(r["product_id"])
            items.append({
                "id": p.id if p else r["product_id"],
                "sku": p.sku if p else "",
                "name": r["name"],
                "price": r["price"],
                "stock": r["stock"],
                "score": r["score"],
                "reason": r["reason"],
                "matched_tags": r.get("matched_tags", []),
            })
        return {"items": items, "excluded": result.data.get("excluded", []), "method": "llm"}

    # 降级：关键词匹配（原逻辑，保留 sku/price 字符串）
    items = [{"id": p.id, "sku": p.sku, "name": p.name, "price": str(p.price)} for p in candidates]
    return {"items": items, "excluded": [], "method": "keyword"}


def _llm_answer(text: str, session: Optional[Session] = None) -> Optional[str]:
    """真实 LLM 回答（并落审计）。未配置 key / 网络失败 → None（交关键词兜底）。"""
    if not text:
        return None
    try:
        result = generate_text(
            f"{CHAT_SYSTEM_PROMPT}\n用户：{text}\n客服：",
            temperature=0.3,
            max_tokens=200,
        )
        answer = (getattr(result, "text", "") or "").strip()
        _audit_llm(session, text, answer, result)
        return answer or None
    except (LLMError, Exception) as e:  # 无 key / 超时 / 提供商全失败 → 降级
        _audit_llm(session, text, "", None, error=str(e))
        return None


def _audit_llm(session, prompt: str, response: str, result, error: Optional[str] = None) -> None:
    """把一次 LLM 调用写进 llm_interactions 审计表（session 为 None 时由 record 跳过）。"""
    record_llm_interaction(
        session,
        prompt=prompt,
        response=response,
        status="error" if error else "success",
        model=getattr(result, "model", None) if result is not None else None,
        provider=getattr(result, "provider", None) if result is not None else None,
        tokens=getattr(result, "tokens", 0) if result is not None else 0,
        cost=getattr(result, "cost", 0.0) if result is not None else 0.0,
        error=error,
    )


def _keyword_answer(text: str) -> str:
    """关键词兜底（真实 LLM 不可用时的最后保障）。"""
    if "退款" in text or "退货" in text:
        return "请在工单中发起退款申请，我们会为您审批处理。"
    if "物流" in text or "快递" in text or "发货" in text:
        return "您可在订单详情中查询物流进度。"
    return f"已收到您的问题：{text}，客服将尽快为您解答。"
