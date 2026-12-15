"""LLM 调用审计：写 llm_interactions 表（幂等键 interaction_id 自动生成）。

每次 LLM 调用写一条审计，记录 prompt/response/模型/token/成本/耗时/状态/错误。
审计失败不影响主流程（静默忽略）。
"""
from __future__ import annotations

from uuid import uuid4

from ..enums import InteractionStatus
from ..models import LLMInteraction


def record_llm_interaction(session, *, prompt: str, response: str = "", status: str = "success",
                           session_id=None, model: str | None = None, provider: str | None = None,
                           tokens: int = 0, cost: float = 0.0, latency_ms: int = 0,
                           error: str | None = None) -> None:
    """写一条 LLM 调用审计。session 为 None 时跳过（如纯查询场景）。"""
    if session is None:
        return
    try:
        it = LLMInteraction(
            interaction_id=f"inter_{uuid4().hex[:12]}",
            session_id=session_id,
            model=model or "unknown",
            provider=provider or "unknown",
            prompt_text=(prompt or "")[:2000],
            response_text=(response or "")[:2000],
            total_tokens=int(tokens or 0),
            cost_usd=float(cost or 0.0),
            latency_ms=int(latency_ms or 0),
            status=InteractionStatus(status if status in {e.value for e in InteractionStatus} else "success"),
            error_message=error,
        )
        session.add(it)
        session.commit()
    except Exception:  # noqa: BLE001 —— 审计失败不阻断主流程
        pass
