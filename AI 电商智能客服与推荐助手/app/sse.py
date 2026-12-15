"""Agent 对话 SSE 流式输出：逐 token 推 message，工具调用推 tool_call，结束推 done，错误推 error。

- 帧格式严格为「event 行 + data 行 + 空行」，禁止多写字段；
- 心跳：每 interval 秒无输出发注释帧 ``: ping``；
- 取消：检测到客户端断开立即停止推理（is_disconnected 回调），发 error 帧收尾不静默断开；
- 多轮工具循环 max_iterations 上限，超限发 MAX_ITERATIONS error 帧收尾。
"""
from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator, Callable, Optional

SSE_EVENTS = ("message", "tool_call", "card", "done", "error")
DEFAULT_HEARTBEAT = 15.0
DEFAULT_MAX_ITERATIONS = 8

# 响应头：防缓冲 / 防 nginx 缓冲，逐事件 flush
SSE_HEADERS = {
    "Content-Type": "text/event-stream",
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
}


def format_sse(event: str, data: dict) -> str:
    """SSE 帧：event 行 + data 行 + 空行（帧间一个空行分隔）。"""
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def format_comment(comment: str) -> str:
    """SSE 注释帧（心跳）。"""
    return f": {comment}\n\n"


async def stream_chat(
    llm_stream: Callable[[int], AsyncIterator[dict]],
    *,
    execute_tool: Optional[Callable] = None,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
    is_disconnected: Optional[Callable[[], bool]] = None,
) -> AsyncIterator[str]:
    """逐 token 流式输出。

    ``llm_stream(iteration)`` 是异步迭代器，yield 事件：
    - ``{"type":"delta","content":...}`` 文本增量；
    - ``{"type":"tool_call","name":...,"arguments":...}`` 工具调用；
    - ``{"type":"done","finish_reason":...,"usage":...}`` 结束。

    工具执行结果不推给前端，由 ``execute_tool`` 回填给 LLM 继续推理。
    """
    for iteration in range(max_iterations):
        got_tool = False
        async for event in llm_stream(iteration):
            # 取消：客户端断开 → 发 error 帧收尾（不静默断开）
            if is_disconnected is not None and is_disconnected():
                yield format_sse("error", {"error": {"code": "CLIENT_DISCONNECTED", "message": "客户端断开"}})
                return
            kind = event.get("type")
            if kind == "delta":
                yield format_sse("message", {"delta": {"content": event.get("content", "")}})
            elif kind == "tool_call":
                yield format_sse("tool_call", {"name": event["name"], "arguments": event.get("arguments", {})})
                if execute_tool is not None:
                    result = await execute_tool(event["name"], event.get("arguments", {}))
                    # 工具执行成功 → 推送结构化「卡片」事件（供前端渲染推荐/订单/工单卡片）
                    if result is not None and isinstance(result, dict):
                        yield format_sse("card", {"tool": event["name"], "result": result})
                got_tool = True
                break  # 回填后进入下一轮
            elif kind == "done":
                yield format_sse("done", {
                    "finish_reason": event.get("finish_reason", "stop"),
                    "usage": event.get("usage", {}),
                })
                return
        # 空流 / 无 done 的流 → 仍发 done（不崩溃）
        if not got_tool:
            yield format_sse("done", {"finish_reason": "stop", "usage": {}})
            return
    yield format_sse("error", {"error": {"code": "MAX_ITERATIONS", "message": f"超过 max_iterations={max_iterations}"}})


async def with_heartbeat(frames: AsyncIterator[str], interval: float = DEFAULT_HEARTBEAT) -> AsyncIterator[str]:
    """流式输出中插入心跳注释帧：每 interval 秒无输出发一条 ``: ping``。

    用生产者/消费者 + 队列实现，避免 ``wait_for(__anext__)`` 取消异步生成器导致流被破坏。
    """
    queue: asyncio.Queue = asyncio.Queue()

    async def producer():
        async for frame in frames:
            await queue.put(frame)
        await queue.put(None)  # 结束标记

    task = asyncio.create_task(producer())
    try:
        while True:
            try:
                frame = await asyncio.wait_for(queue.get(), timeout=interval)
            except asyncio.TimeoutError:
                yield format_comment("ping")
                continue
            if frame is None:
                break
            yield frame
    finally:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
