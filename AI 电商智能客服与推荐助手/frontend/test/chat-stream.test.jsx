// 对话流式渲染 hook + 组件测试。
import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, renderHook, act } from '@testing-library/react';

import { useChatStream } from '../src/chat/useChatStream.js';
import { StreamingMessage } from '../src/chat/StreamingMessage.jsx';
import { StreamState } from '../src/chat/stream-processor.js';


function mockStream(frames) {
  return new ReadableStream({
    start(controller) {
      for (const f of frames) controller.enqueue(new TextEncoder().encode(f));
      controller.close();
    },
  });
}


describe('useChatStream 流式渲染', () => {
  it('正常流式：逐 token 上屏 + done + usage', async () => {
    const fetchStream = async () => ({ body: mockStream([
      'event: message\ndata: {"delta":{"content":"你"}}\n\n',
      'event: message\ndata: {"delta":{"content":"好"}}\n\n',
      'event: done\ndata: {"finish_reason":"stop","usage":{"total_tokens":5}}\n\n',
    ]) });
    const { result } = renderHook(() => useChatStream({ fetchStream }));
    await act(async () => { await result.current.start('问'); });
    expect(result.current.assistantText).toBe('你好');
    expect(result.current.state).toBe(StreamState.DONE);
    expect(result.current.usage).toEqual({ total_tokens: 5 });
  });

  it('工具调用：占位 chip 出现又消失，结果不混入文案', async () => {
    const fetchStream = async () => ({ body: mockStream([
      'event: tool_call\ndata: {"name":"query_order","arguments":{}}\n\n',
      'event: message\ndata: {"delta":{"content":"订单已查"}}\n\n',
      'event: done\ndata: {"finish_reason":"stop","usage":{}}\n\n',
    ]) });
    const { result } = renderHook(() => useChatStream({ fetchStream }));
    await act(async () => { await result.current.start('问'); });
    expect(result.current.toolCall).toBe(null);        // chip 已移除
    expect(result.current.assistantText).toBe('订单已查'); // 工具结果不混入
  });

  it('error 帧显示 error.message', async () => {
    const fetchStream = async () => ({ body: mockStream([
      'event: error\ndata: {"error":{"code":"MAX_ITERATIONS","message":"超过上限"}}\n\n',
    ]) });
    const { result } = renderHook(() => useChatStream({ fetchStream }));
    await act(async () => { await result.current.start('问'); });
    expect(result.current.state).toBe(StreamState.ERROR);
    expect(result.current.error).toBe('超过上限');
  });

  it('网络断开 → ERROR 显示连接中断', async () => {
    const fetchStream = async () => { throw new Error('network'); };
    const { result } = renderHook(() => useChatStream({ fetchStream }));
    await act(async () => { await result.current.start('问'); });
    expect(result.current.state).toBe(StreamState.ERROR);
    expect(result.current.error).toBe('连接中断，请重试');
  });

  it('取消 abort 中断、无 error 态', async () => {
    const fetchStream = ({ signal }) => new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    });
    const { result } = renderHook(() => useChatStream({ fetchStream }));
    let p;
    act(() => { p = result.current.start('问'); });
    act(() => result.current.stop());
    await act(async () => { await p; });
    expect(result.current.state).not.toBe(StreamState.ERROR);
    expect(result.current.error).toBe(null);
  });
});


describe('StreamingMessage 组件', () => {
  it('工具调用显示占位 chip', () => {
    render(<StreamingMessage toolCall="query_order" state={StreamState.TOOL_CALLING} text="" />);
    expect(screen.getByTestId('tool-chip')).toBeTruthy();
    expect(screen.getByTestId('tool-chip').textContent).toContain('查询订单');
  });

  it('error 显示文案', () => {
    render(<StreamingMessage error="连接中断，请重试" state={StreamState.ERROR} text="" />);
    expect(screen.getByTestId('stream-error').textContent).toBe('连接中断，请重试');
  });
});
