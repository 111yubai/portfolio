"""流式 Agent：把「流式 LLM + 工具调用 + 护栏 + 审批门 + 审计/成本」接到 app.sse.stream_chat。

- 工具调用：persona 工具白名单序列化成 function-calling schema 传给 LLM，LLM 发起 tool_calls
  → 四层护栏 → 破坏性挂审批门 → 结果回填继续流式；
- 会话落库：消息持久化到 AgentSession + AgentMessage（断线/审批后可续跑）；
- 输出安全：assistant 回复经 filter_output 过滤后落库；
- 可观测：每次回合落 llm_interactions 审计 + 指标（tokens/成本/延迟），超成本上限熔断；
- 超长历史截断到最近 max_history 条，防撑爆上下文。
"""
from __future__ import annotations

import json
import os
import time
from typing import AsyncIterator, Callable, Optional
from uuid import uuid4

from sqlalchemy import select

from .approval import APPROVAL_REQUIRED, ApprovalManager
from .llm.audit import record_llm_interaction
from .models import AgentMessage, AgentSession, MessageRole
from .observability import metrics as app_metrics
from .observability import record_llm_call
from .persona import render_system_prompt, tools_for_persona
from .safety import filter_output
from .sse import format_sse, stream_chat
from .tools import Guardrail

# DeepSeek 计费单价（美元 / 1k token），与 app.llm.providers.DeepSeekProvider 对齐
DEEPSEEK_PRICE_PER_1K = 0.001


def _tool_to_function(tool) -> dict:
    """工具 → OpenAI function-calling schema（缺 properties 的必填项按 string 兜底）。"""
    params = tool.params or {}
    properties = dict(params.get("properties") or {})
    required = list(params.get("required") or [])
    for name in required:
        properties.setdefault(name, {"type": "string"})
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": (tool.description or tool.docstring or tool.name).strip(),
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


class PendingApproval(Exception):
    """破坏性工具需审批：挂起。"""

    def __init__(self, gate_id: str, tool_name: str, args: Optional[dict] = None):
        self.gate_id = gate_id
        self.tool_name = tool_name
        self.args = args or {}
        super().__init__(f"待审批：{tool_name} {gate_id}")


class StreamingAgent:
    """流式对话编排器。llm_stream_factory(messages, tools) -> AsyncIterator[统一事件]。"""

    def __init__(self, llm_stream_factory: Callable[..., AsyncIterator[dict]],
                 guardrail: Optional[Guardrail] = None, approval: Optional[ApprovalManager] = None,
                 persona: str = "customer", max_iterations: int = 8,
                 model: Optional[str] = None, provider: Optional[str] = None,
                 max_history: int = 20, cost_limit: float = 0.0, tools: Optional[list] = None):
        self.llm_stream_factory = llm_stream_factory
        self.guardrail = guardrail or Guardrail()
        self.approval = approval or ApprovalManager()
        self.persona = persona
        self.max_iterations = max_iterations
        self.model = model or os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.provider = provider or "deepseek"
        self.max_history = max_history
        self.cost_limit = cost_limit
        self.tools = tools or []

    # ---------- 会话落库 ----------
    def _get_session(self, session, session_id: str):
        return session.execute(
            select(AgentSession).where(AgentSession.session_id == session_id)
        ).scalar_one_or_none()

    @staticmethod
    def _can_access(sess: AgentSession, user: dict) -> bool:
        """会话归属校验：本人，或客服/管理员（审批/续跑/转人工场景）。"""
        return sess.user_id == user["sub"] or user.get("role") in ("agent", "admin")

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
        return [{"role": m.role.value, "content": m.content, "tool_name": m.tool_name, "tool_args": m.tool_args}
                for m in msgs]

    def _set_state(self, session, sess: AgentSession, state: str, **extra) -> None:
        sess.context_json = {"state": state, **extra}
        session.commit()

    # ---------- 记忆 ----------
    def _memory_context(self, session, user: dict, user_message: str) -> str:
        """注入短期偏好（AgentMemory）+ 长期记忆（向量），作为 system prompt 上下文。"""
        parts: list[str] = []
        try:
            from .memory import get_store
            prefs = get_store().recent(session, ("user", user["sub"], "preference"), n=5)
            for p in prefs:
                parts.append(f"用户偏好：{json.dumps(p, ensure_ascii=False)}")
        except Exception:  # noqa: BLE001 —— 记忆读取失败不阻断对话
            pass
        try:
            from .memory import get_long_term
            for hit in get_long_term().search_long_term(user_message, top_k=3):
                text = (hit or {}).get("text", "")
                if text:
                    parts.append(f"相关历史记忆：{text}")
        except Exception:  # noqa: BLE001
            pass
        return "\n".join(parts)

    def _store_memory(self, user: dict, user_message: str) -> None:
        """把用户消息沉淀为长期记忆（尽力而为，失败不影响对话）。"""
        try:
            from .memory import get_long_term
            get_long_term().store_long_term(f"用户说：{user_message}", {"user_id": user["sub"]})
        except Exception:  # noqa: BLE001
            pass

    # ---------- 流式 ----------
    async def stream_turn(self, session, user: dict, user_message: str, session_id: str) -> AsyncIterator[str]:
        """一轮流式对话（会话落库，按用户隔离）。"""
        sess = self._get_session(session, session_id)
        if sess is not None and sess.user_id != user["sub"]:
            yield format_sse("error", {"error": {"code": "FORBIDDEN", "message": "会话不属于当前用户"}})
            return
        sess = self._get_or_create(session, session_id, user)
        self._append_message(session, sess, "user", user_message)
        memory_ctx = self._memory_context(session, user, user_message)
        system_prompt = render_system_prompt(self.persona, user_profile=user, context=memory_ctx)
        history = self._history(session, sess)
        async for frame in self._loop(session, user, sess, system_prompt, history):
            yield frame
        self._store_memory(user, user_message)

    async def resume_stream(self, session, user: dict, session_id: str) -> AsyncIterator[str]:
        """审批通过后从落库状态续跑流式（不自动重试）。"""
        sess = self._get_session(session, session_id)
        if sess is None:
            yield format_sse("error", {"error": {"code": "SESSION_NOT_FOUND", "message": "会话不存在"}})
            return
        if not self._can_access(sess, user):
            yield format_sse("error", {"error": {"code": "FORBIDDEN", "message": "无权续跑该会话"}})
            return
        state = sess.context_json or {}
        if state.get("state") != "awaiting_approval":
            yield format_sse("done", {"finish_reason": state.get("state", "idle")})
            return

        gate_id = state.get("gate_id")
        gate = self.approval.get_gate(session, gate_id)
        if gate is None:
            yield format_sse("error", {"error": {"code": "GATE_NOT_FOUND", "message": f"门 {gate_id} 不存在"}})
            return
        if gate.status.value != "approved":
            yield format_sse("done", {"finish_reason": "awaiting_approval", "gate_id": gate_id})
            return

        # 批准 → 确定性重放 + 回填 + 继续流式循环
        result = self.approval.replay(session, gate_id)
        self._append_message(session, sess, "tool", json.dumps(result, ensure_ascii=False),
                             tool_name=state.get("tool"), tool_args=state.get("args"))
        system_prompt = render_system_prompt(self.persona, user_profile=user, context="")
        history = self._history(session, sess)
        async for frame in self._loop(session, user, sess, system_prompt, history):
            yield frame

    async def _loop(self, session, user, sess, system_prompt, history) -> AsyncIterator[str]:
        messages = self._build_messages(system_prompt, history)
        captured = {"prompt": "", "tokens": 0, "tool_call": None}
        start = time.perf_counter()

        async def llm_stream(_iteration: int) -> AsyncIterator[dict]:
            captured["prompt"] = json.dumps(messages, ensure_ascii=False)
            async for event in self.llm_stream_factory(messages, self.tools):
                if isinstance(event, dict):
                    if event.get("type") == "tool_call":
                        captured["tool_call"] = event
                    elif event.get("type") == "done":
                        captured["tokens"] += int((event.get("usage") or {}).get("total_tokens", 0))
                yield event

        async def execute_tool(name: str, args: dict):
            guard = self.guardrail.execute(name, session, user, args)
            if guard.get("error") == "requires_approval_blocked":
                action_type = APPROVAL_REQUIRED.get(name, "manual_override")
                gate_id = self.approval.open_gate(session, name, action_type, args, user["sub"])
                raise PendingApproval(gate_id, name, args)
            if guard.get("error"):
                raise RuntimeError(guard["error"])
            # 落库（工具结果，供历史回看）
            self._append_message(session, sess, "tool", json.dumps(guard, ensure_ascii=False),
                                 tool_name=name, tool_args=args)
            # 原生 function-calling 往返：assistant(tool_calls) + tool(结果) 追加到 messages
            tc = captured.get("tool_call") or {}
            cid = tc.get("id") or f"call_{uuid4().hex[:8]}"
            messages.append({"role": "assistant", "content": None, "tool_calls": [
                {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}},
            ]})
            messages.append({"role": "tool", "tool_call_id": cid,
                             "content": json.dumps(guard, ensure_ascii=False)})
            return guard

        # 成本熔断（与 LLMClient 同源：metrics.total_cost + LLM_COST_LIMIT）
        if self.cost_limit > 0 and app_metrics.snapshot()["total_cost"] > self.cost_limit:
            yield format_sse("error", {"error": {"code": "COST_LIMIT", "message": "成本熔断：累计成本已达单日上限"}})
            return

        reply_parts = []
        try:
            async for frame in stream_chat(llm_stream, execute_tool=execute_tool,
                                           max_iterations=self.max_iterations):
                if frame.startswith("event: message"):
                    reply_parts.append(self._extract_delta(frame))
                yield frame
        except PendingApproval as e:
            self._set_state(session, sess, "awaiting_approval", gate_id=e.gate_id, tool=e.tool_name, args=e.args)
            self._record_llm(session, sess, captured, "", "success", start)
            yield format_sse("done", {"finish_reason": "awaiting_approval",
                                      "gate_id": e.gate_id, "tool": e.tool_name})
            return
        except RuntimeError as e:
            self._set_state(session, sess, "error", error=str(e))
            self._record_llm(session, sess, captured, "", "error", start, str(e))
            yield format_sse("error", {"error": {"code": "TOOL_ERROR", "message": str(e)}})
            return

        # 正常结束 → 输出安全过滤 + 落库 assistant 消息 + done 状态 + 审计/指标
        reply = filter_output("".join(reply_parts))
        if reply:
            self._append_message(session, sess, "assistant", reply)
        self._set_state(session, sess, "done")
        self._record_llm(session, sess, captured, reply, "success", start)

    def _record_llm(self, session, sess, captured: dict, reply: str, status: str,
                    start: float, error: Optional[str] = None) -> None:
        """记录一次流式回合：写指标（tokens/成本/延迟）+ llm_interactions 审计。"""
        tokens = int(captured.get("tokens", 0))
        cost = round(tokens * DEEPSEEK_PRICE_PER_1K / 1000, 6)
        latency_ms = round((time.perf_counter() - start) * 1000)
        record_llm_call(self.provider, tokens=tokens, cost=cost, latency_ms=latency_ms, error=error)
        record_llm_interaction(
            session, prompt=captured.get("prompt", ""), response=reply, status=status,
            session_id=sess.id, model=self.model, provider=self.provider,
            tokens=tokens, cost=cost, latency_ms=latency_ms, error=error,
        )

    def _build_messages(self, system_prompt: str, history: list) -> list:
        """把落库历史转成 OpenAI messages；tool 消息重建为 assistant(tool_calls)+tool 往返。"""
        msgs = []
        for m in history:
            role = m.get("role")
            if role == "user":
                msgs.append({"role": "user", "content": m.get("content") or ""})
            elif role == "assistant":
                msgs.append({"role": "assistant", "content": m.get("content") or ""})
            elif role == "tool":
                name = m.get("tool_name") or "unknown"
                args = m.get("tool_args") or {}
                cid = f"call_{uuid4().hex[:8]}"
                msgs.append({"role": "assistant", "content": None, "tool_calls": [
                    {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}},
                ]})
                msgs.append({"role": "tool", "tool_call_id": cid, "content": m.get("content") or ""})
        if len(msgs) > self.max_history:
            msgs = msgs[-self.max_history:]
        return [{"role": "system", "content": system_prompt}] + msgs

    @staticmethod
    def _extract_delta(frame: str) -> str:
        for line in frame.split("\n"):
            if line.startswith("data:"):
                try:
                    data = json.loads(line[5:].strip())
                    return data.get("delta", {}).get("content", "")
                except (json.JSONDecodeError, ValueError):
                    return ""
        return ""


def build_streaming_agent(persona: str = "customer") -> StreamingAgent:
    """从 env 构建真实流式 Agent（无 API key 时用 mock 回复，便于本地跑通）。"""
    from .llm.streaming import mock_stream_fn, real_stream_fn, stream_chat_completion

    tools = [_tool_to_function(t) for t in tools_for_persona(persona)]
    cost_limit = float(os.getenv("LLM_COST_LIMIT", "0"))
    api_key = os.getenv("DEEPSEEK_API_KEY", "")
    if api_key:
        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
        model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

        def llm_stream_factory(messages, tools=None):
            return stream_chat_completion(real_stream_fn(base_url, api_key, model, messages, tools=tools))
        provider = "deepseek"
    else:
        def llm_stream_factory(messages, tools=None):
            return stream_chat_completion(mock_stream_fn(text="（未配置 LLM API key，这是 mock 回复）"))
        model, provider = "mock", "mock"

    return StreamingAgent(llm_stream_factory, Guardrail(), ApprovalManager(), persona=persona,
                          model=model, provider=provider, cost_limit=cost_limit, tools=tools)
