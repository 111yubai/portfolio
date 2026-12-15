"""评价分析业务逻辑（异步长任务用）。

情感分类：优先走 LLM 结构化输出（app.sentiment），无 key / 失败时降级规则关键词兜底。
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..enums import ReviewSentiment
from ..models import Review

_POSITIVE = {"好", "棒", "满意", "喜欢", "推荐", "赞", "优秀", "快", "便宜", "性价比"}
_NEGATIVE = {"差", "坏", "慢", "贵", "失望", "烂", "退货", "退款", "破损", "延迟"}
_ASPECT_KW = {
    "物流": ["物流", "快递", "发货", "配送", "快", "慢", "延迟"],
    "质量": ["质量", "做工", "材质", "好", "坏", "破损"],
    "价格": ["价格", "便宜", "贵", "性价比"],
    "服务": ["客服", "服务", "态度"],
}


def _rule_analyze_text(text: str) -> dict:
    """规则化情感/维度分析（LLM 不可用时的兜底）。"""
    text = text or ""
    pos = sum(1 for w in _POSITIVE if w in text)
    neg = sum(1 for w in _NEGATIVE if w in text)
    if pos > neg:
        sentiment = ReviewSentiment.positive
    elif neg > pos:
        sentiment = ReviewSentiment.negative
    elif pos == neg and pos > 0:
        sentiment = ReviewSentiment.mixed
    else:
        sentiment = ReviewSentiment.neutral

    polarity = sentiment.value
    aspects = []
    for aspect, kws in _ASPECT_KW.items():
        if any(kw in text for kw in kws):
            aspects.append({"aspect": aspect, "polarity": polarity, "confidence": 0.8})
    return {"sentiment": sentiment.value, "aspects": aspects}


def _llm_analyze_text(text: str) -> dict | None:
    """LLM 结构化情感分类；成功返回 {sentiment, aspects}，失败返回 None（交规则兜底）。"""
    from ..llm import generate_text
    from ..sentiment import run_sentiment

    def _call(prompt: str, **kw) -> str:
        return generate_text(prompt, **kw).text

    try:
        r = run_sentiment(text, _call, max_retries=1)
    except Exception:  # noqa: BLE001 —— 任何 LLM 异常都降级规则
        return None
    if not r.ok or not r.data:
        return None

    sentiment = ReviewSentiment(r.data.get("sentiment", "neutral"))
    aspects = [
        {"aspect": e.get("name"), "polarity": e.get("sentiment"), "confidence": e.get("confidence", 0.8)}
        for e in r.data.get("entities", []) or []
        if e.get("name")
    ]
    return {"sentiment": sentiment.value, "aspects": aspects}


def analyze_text(text: str | None) -> dict:
    """情感/维度分析：LLM 结构化优先，失败降级规则。"""
    text = (text or "").strip()
    if text:
        llm_result = _llm_analyze_text(text)
        if llm_result is not None:
            return llm_result
    return _rule_analyze_text(text)


def analyze_product(session: Session, product_id: int) -> dict:
    """批量分析某商品的评价并回写 sentiment/aspects_json。"""
    reviews = session.execute(select(Review).where(Review.product_id == product_id)).scalars().all()
    for r in reviews:
        result = analyze_text(r.content)
        r.sentiment = ReviewSentiment(result["sentiment"])
        r.aspects_json = result["aspects"]
    return {"product_id": product_id, "analyzed": len(reviews)}
