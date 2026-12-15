"""SSE 流式输出测试：帧格式 / 正常流式 / 心跳 / 工具调用 / done / error / 取消 / 超限。"""
from __future__ import annotations

import asyncio

from app.sse import (
    SSE_HEADERS,
    format_comment,
    format_sse,
    stream_chat,
    with_heartbeat,
)


def collect(agen) -> list:
    async def _c():
        return [f async for f in agen]
    return asyncio.run(_c())


def _llm_stream(events_per_iter):
    async def gen(iteration):
        for ev in events_per_iter(iteration):
            yield ev
    return gen


# ---------- 帧格式 ----------

def test_format_sse_frame():
    assert format_sse("message", {"delta": {"content": "你好"}}) == (
        'event: message\ndata: {"delta":{"content":"你好"}}\n\n'
    )


def test_format_comment():
    assert format_comment("ping") == ': ping\n\n'


def test_sse_headers():
    assert SSE_HEADERS["Content-Type"] == "text/event-stream"
    assert SSE_HEADERS["Cache-Control"] == "no-cache"
    assert SSE_HEADERS["X-Accel-Buffering"] == "no"


# ---------- 正常流式：连续 message 帧 ----------

def test_normal_streaming():
    def events(i):
        return [
            {"type": "delta", "content": "你"},
            {"type": "delta", "content": "好"},
            {"type": "done", "finish_reason": "stop", "usage": {"total_tokens": 10}},
        ]
    frames = collect(stream_chat(_llm_stream(events)))
    assert frames == [
        'event: message\ndata: {"delta":{"content":"你"}}\n\n',
        'event: message\ndata: {"delta":{"content":"好"}}\n\n',
        'event: done\ndata: {"finish_reason":"stop","usage":{"total_tokens":10}}\n\n',
    ]


# ---------- 心跳 ----------

def test_heartbeat():
    async def slow():
        yield 'event: message\ndata: {}\n\n'
        await asyncio.sleep(0.2)  # 长时间无输出
        yield 'event: done\ndata: {}\n\n'

    frames = collect(with_heartbeat(slow(), interval=0.05))
    assert frames[0].startswith('event: message')
    assert any(f == ': ping\n\n' for f in frames)  # 心跳帧
    assert frames[-1].startswith('event: done')


# ---------- 工具调用：tool_call 帧 + 结果不推前端 ----------

def test_tool_call_frame_and_no_result_pushed():
    executed = []

    async def execute(name, args):
        executed.append((name, args))

    def events(i):
        if i == 0:
            return [{"type": "tool_call", "name": "query_order", "arguments": {"order_id": "x"}}]
        return [
            {"type": "delta", "content": "订单已查到"},
            {"type": "done", "finish_reason": "stop", "usage": {}},
        ]

    frames = collect(stream_chat(_llm_stream(events), execute_tool=execute))
    assert frames[0].startswith('event: tool_call')
    assert '"name":"query_order"' in frames[0]
    assert '"arguments":{"order_id":"x"}' in frames[0]
    assert frames[1].startswith('event: message')  # 工具结果不推前端，仅回填后推回复
    assert frames[2].startswith('event: done')
    assert executed == [("query_order", {"order_id": "x"})]


def test_tool_call_emits_card():
    """工具执行成功返回 dict → 推送 card 事件（结构化卡片）。"""
    async def execute(name, args):
        return {"status": "FOUND", "order": {"id": "x", "state": "shipped"}}

    def events(i):
        if i == 0:
            return [{"type": "tool_call", "name": "query_order", "arguments": {"order_id": "x"}}]
        return [{"type": "delta", "content": "订单已查到"}, {"type": "done", "finish_reason": "stop", "usage": {}}]

    frames = collect(stream_chat(_llm_stream(events), execute_tool=execute))
    assert frames[0].startswith('event: tool_call')
    assert frames[1].startswith('event: card')
    assert '"tool":"query_order"' in frames[1]
    assert '"status":"FOUND"' in frames[1]
    assert frames[2].startswith('event: message')


# ---------- done / 空 content ----------

def test_done_frame():
    def events(i):
        return [{"type": "done", "finish_reason": "stop", "usage": {"total_tokens": 5}}]
    frames = collect(stream_chat(_llm_stream(events)))
    assert frames == ['event: done\ndata: {"finish_reason":"stop","usage":{"total_tokens":5}}\n\n']


def test_empty_content_still_done():
    def events(i):
        return []  # 空流
    frames = collect(stream_chat(_llm_stream(events)))
    assert len(frames) == 1
    assert frames[0].startswith('event: done')


# ---------- 取消：客户端断开 → error 帧收尾 ----------

def test_client_disconnect():
    def events(i):
        return [{"type": "delta", "content": "a"}, {"type": "delta", "content": "b"}]

    state = {"n": 0}

    def is_disconnected():
        state["n"] += 1
        return state["n"] > 1  # 第二个事件时断开

    frames = collect(stream_chat(_llm_stream(events), is_disconnected=is_disconnected))
    assert frames[0].startswith('event: message')
    assert frames[1].startswith('event: error')
    assert 'CLIENT_DISCONNECTED' in frames[1]


# ---------- 多轮工具超限 → MAX_ITERATIONS error ----------

def test_max_iterations_error():
    def events(i):
        return [{"type": "tool_call", "name": "t", "arguments": {}}]

    async def execute(name, args):
        return None

    frames = collect(stream_chat(_llm_stream(events), execute_tool=execute, max_iterations=2))
    assert frames[0].startswith('event: tool_call')
    assert frames[1].startswith('event: tool_call')
    assert frames[2].startswith('event: error')
    assert 'MAX_ITERATIONS' in frames[2]
