"""流式 LLM + tool-calling 适配器。

把 OpenAI 兼容的流式 SSE delta 解析成统一事件（供 app.sse.stream_chat 消费）：
- ``{"type":"delta","content":...}``  文本增量
- ``{"type":"tool_call","name":...,"arguments":{...}}``  工具调用（arguments 分片会被拼接）
- ``{"type":"done","finish_reason":...,"usage":{...}}``  结束
"""
from __future__ import annotations

import json
from typing import AsyncIterator, Optional


async def stream_chat_completion(stream_fn) -> AsyncIterator[dict]:
    """stream_fn：异步生成器，yield OpenAI 兼容的流式 delta 对象。产出统一事件。"""
    tool_calls: dict = {}
    finish_reason = None
    usage = None

    async for chunk in stream_fn:
        choices = chunk.get("choices") or []
        if not choices:
            continue
        choice = choices[0]
        delta = choice.get("delta") or {}

        content = delta.get("content")
        if content:
            yield {"type": "delta", "content": content}

        for tc in delta.get("tool_calls") or []:
            idx = tc.get("index", 0)
            slot = tool_calls.setdefault(idx, {"id": "", "name": "", "arguments": ""})
            if tc.get("id"):
                slot["id"] = tc["id"]
            fn = tc.get("function") or {}
            if fn.get("name"):
                slot["name"] = fn["name"]
            if fn.get("arguments"):
                slot["arguments"] += fn["arguments"]  # arguments 分片拼接

        if choice.get("finish_reason"):
            finish_reason = choice["finish_reason"]
        if chunk.get("usage"):
            usage = chunk["usage"]

    if tool_calls:
        for idx in sorted(tool_calls):
            slot = tool_calls[idx]
            yield {"type": "tool_call", "id": slot["id"], "name": slot["name"],
                   "arguments": _parse_args(slot["arguments"])}
        yield {"type": "done", "finish_reason": "tool_calls", "usage": usage or {}}
    else:
        yield {"type": "done", "finish_reason": finish_reason or "stop", "usage": usage or {}}


def _parse_args(arguments: str) -> dict:
    try:
        return json.loads(arguments) if arguments else {}
    except (json.JSONDecodeError, ValueError):
        return {}


def mock_stream_fn(text: Optional[str] = None, tool_call: Optional[dict] = None):
    """构造 mock 流式生成器（测试用）：纯文本或一次工具调用（arguments 分片）。"""
    async def gen():
        if tool_call is not None:
            args_json = json.dumps(tool_call.get("arguments", {}), ensure_ascii=False)
            yield {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "call_1", "type": "function",
                 "function": {"name": tool_call.get("name", ""), "arguments": ""}},
            ]}}]}
            for i in range(0, len(args_json), 6):  # 分片发 arguments（模拟真实流式）
                yield {"choices": [{"delta": {"tool_calls": [
                    {"index": 0, "function": {"arguments": args_json[i:i + 6]}},
                ]}}]}
            yield {"choices": [{"delta": {}, "finish_reason": "tool_calls"}], "usage": {"total_tokens": 10}}
        else:
            for ch in (text or ""):
                yield {"choices": [{"delta": {"content": ch}}]}
            yield {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"total_tokens": len(text or "")}}
    return gen()


def real_stream_fn(base_url: str, api_key: str, model: str, messages: list, tools=None):
    """真实流式（OpenAI 兼容 SSE）。生产用，测试不覆盖（需真实 API）。"""
    import httpx

    async def gen():
        body = {
            "model": model,
            "messages": messages,
            "stream": True,
            "temperature": 0.3,
            "stream_options": {"include_usage": True},
        }
        if tools:
            body["tools"] = tools
        async with httpx.AsyncClient(timeout=60) as client:
            async with client.stream(
                "POST", f"{base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=body,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    yield json.loads(data)

    return gen()
