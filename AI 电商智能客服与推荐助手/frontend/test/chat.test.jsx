// 前端对话界面测试：发送 / 滚动 / 停止 / 重试 / 多会话隔离。
import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent, waitFor, renderHook, act } from '@testing-library/react';

import { useChat } from '../src/chat/useChat.js';
import { useAutoScroll } from '../src/chat/useAutoScroll.js';
import { ChatView } from '../src/chat/ChatView.jsx';
import { ChatApp } from '../src/chat/ChatApp.jsx';
import { MessageBubble } from '../src/chat/MessageBubble.jsx';


function typeAndSend(text) {
  const input = screen.getByPlaceholderText('输入消息...');
  fireEvent.change(input, { target: { value: text } });
  fireEvent.keyDown(input, { key: 'Enter' });
}


// ---------- useChat：发送 / 空输入 / 停止 / 重试 / 多会话 ----------

describe('useChat 消息状态', () => {
  it('发送：消息上屏（user + assistant）', async () => {
    const sendMessage = async ({ message }) => `回复: ${message}`;
    const { result } = renderHook(() => useChat('s1', sendMessage));
    await act(async () => { await result.current.send('你好'); });
    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[0]).toMatchObject({ role: 'user', content: '你好' });
    expect(result.current.messages[1]).toMatchObject({ role: 'assistant', content: '回复: 你好' });
  });

  it('空输入禁用（不发送）', async () => {
    const sendMessage = async () => 'x';
    const { result } = renderHook(() => useChat('s1', sendMessage));
    await act(async () => { expect(await result.current.send('   ')).toBe(false); });
    expect(result.current.messages).toHaveLength(0);
  });

  it('停止中断请求（无 error）', async () => {
    const sendMessage = ({ signal }) => new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    });
    const { result } = renderHook(() => useChat('s1', sendMessage));
    let p;
    act(() => { p = result.current.send('你好'); });
    expect(result.current.sending).toBe(true);
    act(() => result.current.stop());
    await act(async () => { await p; });
    expect(result.current.messages).toHaveLength(1); // 仅 user，无 error
  });

  it('error 重试重新发送', async () => {
    let fail = true;
    const sendMessage = async ({ message }) => {
      if (fail) { fail = false; throw new Error('网络错误'); }
      return `回复: ${message}`;
    };
    const { result } = renderHook(() => useChat('s1', sendMessage));
    await act(async () => { await result.current.send('你好'); });
    expect(result.current.messages[1]).toMatchObject({ role: 'error' });
    await act(async () => { await result.current.retry(result.current.messages[1]); });
    expect(result.current.messages).toHaveLength(4); // user + error + user + assistant
    expect(result.current.messages[3]).toMatchObject({ role: 'assistant', content: '回复: 你好' });
  });

  it('多会话消息流独立', async () => {
    const sendMessage = async ({ sessionId, message }) => `${sessionId}:${message}`;
    const r1 = renderHook(() => useChat('s1', sendMessage));
    const r2 = renderHook(() => useChat('s2', sendMessage));
    await act(async () => { await r1.result.current.send('a'); });
    await act(async () => { await r2.result.current.send('b'); });
    expect(r1.result.current.messages).toHaveLength(2);
    expect(r2.result.current.messages).toHaveLength(2);
    expect(r1.result.current.messages[1].content).toBe('s1:a');
    expect(r2.result.current.messages[1].content).toBe('s2:b');
  });
});


// ---------- useAutoScroll：自动滚动 / 用户上滑不强制 ----------

describe('useAutoScroll 滚动', () => {
  it('新消息自动滚到底；用户上滑不强制拉回', () => {
    const el = { scrollTop: 0, scrollHeight: 200, clientHeight: 100 };
    const ref = { current: el };
    const { result, rerender } = renderHook(({ dep }) => useAutoScroll(ref, dep), { initialProps: { dep: 0 } });
    expect(el.scrollTop).toBe(200); // 初始滚到底

    el.scrollTop = 0;               // 用户上滑
    act(() => result.current.onScroll());
    rerender({ dep: 1 });           // 新消息
    expect(el.scrollTop).toBe(0);   // 不强制拉回
  });
});


// ---------- ChatView 组件 ----------

describe('ChatView 对话界面', () => {
  it('输入 + 回车 → 消息上屏 + 清空输入框', async () => {
    const sendMessage = async ({ message }) => `回复: ${message}`;
    render(<ChatView sessionId="s1" sendMessage={sendMessage} />);
    typeAndSend('你好');
    await waitFor(() => expect(screen.getByTestId('msg-assistant').textContent).toBe('回复: 你好'));
    expect(screen.getByTestId('msg-user').textContent).toBe('你好');
    expect(screen.getByPlaceholderText('输入消息...').value).toBe('');
  });

  it('空输入禁用发送按钮', () => {
    render(<ChatView sessionId="s1" sendMessage={async () => 'x'} />);
    expect(screen.getByTestId('send-btn').disabled).toBe(true);
  });

  it('点停止中断请求', async () => {
    const sendMessage = ({ signal }) => new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    });
    render(<ChatView sessionId="s1" sendMessage={sendMessage} />);
    typeAndSend('你好');
    await waitFor(() => expect(screen.getByTestId('stop-btn')).toBeTruthy());
    fireEvent.click(screen.getByTestId('stop-btn'));
    await waitFor(() => expect(screen.queryByTestId('msg-error')).toBeFalsy());
  });

  it('error 点重试重新发送', async () => {
    let fail = true;
    const sendMessage = async ({ message }) => {
      if (fail) { fail = false; throw new Error('网络错误'); }
      return `回复: ${message}`;
    };
    render(<ChatView sessionId="s1" sendMessage={sendMessage} />);
    typeAndSend('你好');
    await waitFor(() => expect(screen.getByTestId('msg-error')).toBeTruthy());
    fireEvent.click(screen.getByTestId('retry-btn'));
    await waitFor(() => expect(screen.getByTestId('msg-assistant').textContent).toBe('回复: 你好'));
  });
});


// ---------- 多会话切换 ----------

describe('ChatApp 多会话', () => {
  it('切换会话消息流独立不串', async () => {
    const sendMessage = async ({ sessionId, message }) => `${sessionId}:${message}`;
    render(<ChatApp sendMessage={sendMessage} />);

    typeAndSend('a');
    await waitFor(() => expect(screen.getByText('s1:a')).toBeTruthy());

    fireEvent.click(screen.getByTestId('new-session')); // 切到 s2
    typeAndSend('b');
    await waitFor(() => expect(screen.getByText('s2:b')).toBeTruthy());

    expect(screen.queryByText('s1:a')).toBeFalsy(); // s1 消息不在 s2 视图
  });
});


// ---------- 富卡片 ----------

describe('MessageBubble 富卡片', () => {
  it('推荐卡片渲染商品', () => {
    render(<MessageBubble message={{ role: 'card', tool: 'recommend_product',
      result: { items: [{ id: 1, name: '蓝牙耳机', price: '199' }] } }} />);
    expect(screen.getByTestId('msg-card')).toBeTruthy();
    expect(screen.getByText(/蓝牙耳机/)).toBeTruthy();
  });

  it('订单卡片渲染状态', () => {
    render(<MessageBubble message={{ role: 'card', tool: 'query_order',
      result: { order: { id: 'o1', state: 'shipped', logistics: { latest: 'in_transit', tracking_no: 'SF1' } } } }} />);
    expect(screen.getByTestId('msg-card')).toBeTruthy();
    expect(screen.getByText(/o1/)).toBeTruthy();
  });
});
