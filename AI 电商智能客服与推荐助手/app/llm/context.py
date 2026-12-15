"""上下文管理：按 token 预算组装 system_prompt + persona + 相关文档 + 消息。

- 组装优先级：system_prompt + persona（固定消耗）→ 相关文档（每条截断）→ 从新到旧挑消息，超预算即停；
- 被丢弃的消息在最前面插入「[早期N条消息已省略]」；
- ``should_summarize`` 判断是否达到摘要触发阈值；
- ``estimate_tokens`` 按项目语言（中文为主）给估算比例。
"""
from __future__ import annotations


class ContextManager:
    def __init__(self, max_tokens: int = 8000, doc_chunk_chars: int = 500, summary_threshold: int = 20):
        self.max_tokens = max_tokens
        self.doc_chunk_chars = doc_chunk_chars
        self.summary_threshold = summary_threshold

    @staticmethod
    def _msg_text(msg) -> str:
        if isinstance(msg, str):
            return msg
        if isinstance(msg, dict):
            return msg.get("content") or msg.get("text") or ""
        return str(msg)

    def estimate_tokens(self, text) -> int:
        """估算 token 数。项目语言以中文为主：1 token ≈ 2 个中文字，1 token ≈ 4 个其他字符（向上取整）。"""
        text = text or ""
        cjk = sum(1 for c in text if "一" <= c <= "鿿")
        other = len(text) - cjk
        return (cjk + 1) // 2 + (other + 3) // 4

    def should_summarize(self, messages, threshold: int | None = None) -> bool:
        """消息数达到阈值（含等于）→ 触发摘要。"""
        threshold = threshold if threshold is not None else self.summary_threshold
        return len(messages) >= threshold

    def assemble_context(self, system_prompt: str, persona: str, messages, relevant_docs=None) -> str:
        """按优先级组装上下文，返回拼接后的文本。"""
        parts = [system_prompt, persona]
        budget = self.max_tokens - self.estimate_tokens(system_prompt) - self.estimate_tokens(persona)
        budget = max(0, budget)

        # 相关文档：每条截断（超长截断，不丢整篇）
        if relevant_docs:
            docs = "\n".join((self._msg_text(d) or "")[:self.doc_chunk_chars] for d in relevant_docs)
            parts.append(docs)
            budget = max(0, budget - self.estimate_tokens(docs))

        # 消息：从新到旧挑，超预算就停
        selected = []
        for msg in reversed(messages):
            text = self._msg_text(msg)
            cost = self.estimate_tokens(text)
            if budget - cost < 0:
                break
            selected.append(text)
            budget -= cost
        selected.reverse()  # 恢复时间正序

        omitted = len(messages) - len(selected)
        if omitted > 0:
            parts.append(f"[早期{omitted}条消息已省略]")
        parts.extend(selected)

        return "\n\n".join(parts)
