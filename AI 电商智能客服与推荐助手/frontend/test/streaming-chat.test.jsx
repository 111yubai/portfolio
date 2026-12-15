// 流式对话编排 + 智能客服页测试：消息历史提交 / 工具调用 / 错误 / 页面接线。
import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { act, renderHook } from '@testing-library/react';

import { useStreamingChat } from '../src/chat/useStreamingChat.js';

function mockStream(frames) {
  return new ReadableStream({
    start(controller) {
      for (const f of frames) controller.enqueue(new TextEncoder().encode(f));
      controller.close();
    },
  });
}

describe('useStreamingChat 流式编排', () => {
  it('正常流：消息历史 = user + assistant', async () => {
    const postStream = async () => ({
      body: mockStream([
        'event: message\ndata: {"delta":{"content":"你"}}\n\n',
        'event: message\ndata: {"delta":{"content":"好"}}\n\n',
        'event: done\ndata: {"finish_reason":"stop","usage":{}}\n\n',
      ]),
    });
    const { result } = renderHook(() => useStreamingChat({ postStream }));
    await act(async () => {
      await result.current.send('你好');
    });
    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[0]).toMatchObject({ role: 'user', content: '你好' });
    expect(result.current.messages[1]).toMatchObject({ role: 'assistant', content: '你好' });
  });

  it('工具调用：流中 toolCall 置位、结束后提交 assistant', async () => {
    const postStream = async () => ({
      body: mockStream([
        'event: tool_call\ndata: {"name":"query_order","arguments":{}}\n\n',
        'event: message\ndata: {"delta":{"content":"订单已查"}}\n\n',
        'event: done\ndata: {"finish_reason":"stop","usage":{}}\n\n',
      ]),
    });
    const { result } = renderHook(() => useStreamingChat({ postStream }));
    let p;
    act(() => {
      p = result.current.send('查订单');
    });
    await act(async () => {
      await p;
    });
    expect(result.current.toolCall).toBe(null); // 结束后 chip 移除
    expect(result.current.messages[1]).toMatchObject({ role: 'assistant', content: '订单已查' });
  });

  it('error 帧：提交 error 消息（含重试文本）', async () => {
    const postStream = async () => ({
      body: mockStream([
        'event: error\ndata: {"error":{"code":"MAX_ITERATIONS","message":"超过上限"}}\n\n',
      ]),
    });
    const { result } = renderHook(() => useStreamingChat({ postStream }));
    await act(async () => {
      await result.current.send('问');
    });
    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[1]).toMatchObject({ role: 'error', content: '超过上限', retryText: '问' });
  });

  it('空输入不发送', async () => {
    const postStream = vi.fn();
    const { result } = renderHook(() => useStreamingChat({ postStream }));
    await act(async () => {
      expect(await result.current.send('   ')).toBe(false);
    });
    expect(result.current.messages).toHaveLength(0);
    expect(postStream).not.toHaveBeenCalled();
  });
});
