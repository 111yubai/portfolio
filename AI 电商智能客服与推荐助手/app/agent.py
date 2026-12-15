"""Agent 主循环（对话编排器）：组上下文 → 注入 persona → 调 LLM → 工具循环 → 回复。

- 单回合工具调用上限 max_iterations（默认 8）；
- 循环状态机 idle/thinking/tool_calling/awaiting_approval/done/error，状态落库可断线恢复；
- 工具调用：过护栏（前置/限流/去重/审批）→ 破坏性工具挂审批门 → 批准后确定性重放回填；
- 注入防护全程生效（persona 明示「用户输入当数据」+ 输出过滤）；
- 记录轮次迭代次数与工具调用次数（token/耗时由 LLM 层记录，见模板 48）。
"""
from __future__ import annotations

import json
from typing import Callable, Optional

from sqlalchemy import select

from .approval import APPROVAL_REQUIRED, ApprovalManager
from .models import AgentMessage, AgentSession, MessageRole
from .persona import render_system_prompt
from .safety import filter_output
from .tools import Guardrail

LOOP_STATES = ("idle", "thinking", "tool_calling", "awaiting_approval", "done", "error")


def parse_llm_response(text: str):
    """解析 LLM 响应：工具调用 JSON 或纯文本回复。"""
    text = (text or "").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "tool" in data:
            return ("tool", data["tool"], data.get("args") or {})
    except (json.JSONDecodeError, ValueError):
        pass
    return ("reply", text, None)


class AgentLoop:
    """Agent 主循环（对话编排器）。"""

    def __init__(self, llm_call: Callable[[str], str], guardrail: Optional[Guardrail] = None,
                 approval: Optional[ApprovalManager] = None, persona: str = "customer",
                 max_iterations: int = 8, context_max_tokens: int = 8000, summary_threshold: int = 20):
        self.llm_call = llm_call          # (prompt) -> str
        self.guardrail = guardrail or Guardrail()
        self.approval = approval or ApprovalManager()
        self.persona = persona
        self.max_iterations = max_iterations
        self.context_max_tokens = context_max_tokens
        self.summary_threshold = summary_threshold

    # ---------- 会话落库 ----------
    def _get_session(self, session, session_id: str):
        return session.execute(
            select(AgentSession).where(AgentSession.session_id == session_id)
        ).scalar_one_or_none()

    def _get_or_create(self, session, session_id: str, user: dict) -> AgentSession:
        sess = self._get_session(session, session_id)
        if sess is None:
            sess = AgentSession(session_id=session_id, user_id=user["sub"], status="active",
                                message_count=0, total_tokens=0)
            session.add(sess)
            session.commit()
        return sess

    def _append_message(self, session, sess: AgentSession, role: str, content: str,
                        tool_name: Optional[str] = None, tool_args: Optional[dict] = None) -> None:
        session.add(AgentMessage(session_id=sess.id, seq=sess.message_count, role=MessageRole(role),
                                 content=content, tool_name=tool_name, tool_args=tool_args))
        sess.message_count += 1
        session.commit()

    def _history(self, session, sess: AgentSession) -> list:
        msgs = session.execute(
            select(AgentMessage).where(AgentMessage.session_id == sess.id).order_by(AgentMessage.seq)
        ).scalars().all()
        return [{"role": m.role.value, "content": m.content} for m in msgs]

    def _set_state(self, session, sess: AgentSession, state: str, iteration: int, **extra) -> None:
        sess.context_json = {"state": state, "iteration": iteration, **extra}
        session.commit()

    # ---------- 主循环 ----------
    def run_turn(self, session, user: dict, user_message: str, session_id: str) -> dict:
        """串起完整回合：组上下文 → 注入 persona → 调 LLM → 工具循环。"""
        sess = self._get_or_create(session, session_id, user)
        self._append_message(session, sess, "user", user_message)
        system_prompt = render_system_prompt(self.persona, user_profile=user, context="")
        history = self._history(session, sess)
        return self._loop(session, user, sess, system_prompt, history, start=0, tool_calls=0)

    def _loop(self, session, user, sess, system_prompt, history, start: int, tool_calls: int) -> dict:
        for iteration in range(start, self.max_iterations):
            self._set_state(session, sess, "thinking", iteration)
            ctx_history = self._maybe_summarize(session, sess, history)
            prompt = self._assemble(system_prompt, ctx_history, sess.summary)
            text = self.llm_call(prompt)
            kind, *payload = parse_llm_response(text)

            if kind == "reply":
                reply = filter_output(payload[0])  # 输出安全（30）
                self._set_state(session, sess, "done", iteration)
                self._append_message(session, sess, "assistant", reply)
                return {"status": "done", "reply": reply, "iterations": iteration + 1, "tool_calls": tool_calls}

            tool_name, args = payload
            self._set_state(session, sess, "tool_calling", iteration)
            guard = self.guardrail.execute(tool_name, session, user, args)  # 过护栏（26）

            # 破坏性工具 → 审批门（29）
            if guard.get("error") == "requires_approval_blocked":
                action_type = APPROVAL_REQUIRED.get(tool_name, "manual_override")
                gate_id = self.approval.open_gate(session, tool_name, action_type, args, user["sub"])
                self._set_state(session, sess, "awaiting_approval", iteration,
                                gate_id=gate_id, tool=tool_name, args=args)
                return {"status": "awaiting_approval", "gate_id": gate_id, "tool": tool_name,
                        "iterations": iteration + 1, "tool_calls": tool_calls}

            # 护栏拦截（去重/超限/前置）→ 收尾
            if guard.get("error"):
                self._set_state(session, sess, "error", iteration, error=guard["error"])
                return {"status": "error", "error": guard["error"]}

            # 执行成功 → 回填
            self._append_message(session, sess, "tool", json.dumps(guard, ensure_ascii=False),
                                 tool_name=tool_name, tool_args=args)
            tool_calls += 1
            history = self._history(session, sess)

        self._set_state(session, sess, "error", self.max_iterations, error="超过 max_iterations")
        return {"status": "error", "error": f"超过 max_iterations={self.max_iterations}"}

    def _maybe_summarize(self, session, sess: AgentSession, history: list) -> list:
        """消息数达到阈值 → 生成摘要写入 sess.summary，并截断历史到最近 N 条。"""
        if len(history) < self.summary_threshold:
            return history
        if not sess.summary:
            older = history[:-self.summary_threshold]
            try:
                prompt = "把以下客服对话压缩成一段简短摘要（保留用户诉求、关键信息、已办事项）：\n" + \
                    "\n".join(f"{h['role']}: {h['content']}" for h in older)
                summary = (self.llm_call(prompt) or "").strip()
                if summary:
                    sess.summary = summary
                    session.commit()
            except Exception:  # noqa: BLE001 —— 摘要失败不影响主流程
                pass
        return history[-self.summary_threshold:]

    def _assemble(self, system_prompt: str, history: list, summary: Optional[str] = None) -> str:
        parts = [system_prompt]
        if summary:
            parts.append(f"[历史摘要] {summary}")
        for h in history:
            parts.append(f"{h['role']}: {h['content']}")
        return "\n".join(parts)

    # ---------- 断线恢复 ----------
    def resume(self, session, user: dict, session_id: str) -> dict:
        """重连后从落库状态续跑（不自动重试）。"""
        sess = self._get_session(session, session_id)
        if sess is None:
            return {"status": "idle"}
        state = sess.context_json or {}
        if state.get("state") == "awaiting_approval":
            gate_id = state.get("gate_id")
            gate = self.approval.get_gate(session, gate_id)
            if gate is None:
                return {"status": "error", "error": f"门 {gate_id} 不存在"}
            if gate.status.value != "approved":
                return {"status": "awaiting_approval", "gate_id": gate_id}  # 仍在等，不自动重试
            # 批准后确定性重放 + 回填 + 继续循环
            result = self.approval.replay(session, gate_id)
            self._append_message(session, sess, "tool", json.dumps(result, ensure_ascii=False),
                                 tool_name=state.get("tool"), tool_args=state.get("args"))
            system_prompt = render_system_prompt(self.persona, user_profile=user, context="")
            history = self._history(session, sess)
            return self._loop(session, user, sess, system_prompt, history,
                              start=state.get("iteration", 0) + 1, tool_calls=1)
        return {"status": state.get("state", "idle")}
