// 流式状态机 + rAF 节流测试。
import { describe, it, expect } from 'vitest';

import { StreamProcessor, StreamState, createTokenBuffer } from '../src/chat/stream-processor.js';


function makeProcessor() {
  const calls = { tokens: [], tools: [], done: [], errors: [], toolEnds: 0 };
  const p = new StreamProcessor({
    onToken: (t) => calls.tokens.push(t),
    onToolCall: (n, a) => calls.tools.push([n, a]),
    onToolCallEnd: () => { calls.toolEnds++; },
    onDone: (r, u) => calls.done.push([r, u]),
    onError: (c, m) => calls.errors.push([c, m]),
  });
  return { p, calls };
}


describe('StreamProcessor 状态机', () => {
  it('连续 message 帧按序追加', () => {
    const { p, calls } = makeProcessor();
    p.processEvent({ event: 'message', data: { delta: { content: '你' } } });
    p.processEvent({ event: 'message', data: { delta: { content: '好' } } });
    expect(calls.tokens).toEqual(['你', '好']);
    expect(p.state).toBe(StreamState.STREAM_TEXT);
  });

  it('tool_call 出占位，下个 message 自动回 STREAM_TEXT', () => {
    const { p, calls } = makeProcessor();
    p.processEvent({ event: 'tool_call', data: { name: 'query_order', arguments: {} } });
    expect(calls.tools).toEqual([['query_order', {}]]); // 空 arguments 也占位
    expect(p.state).toBe(StreamState.TOOL_CALLING);

    p.processEvent({ event: 'message', data: { delta: { content: '订单' } } });
    expect(calls.toolEnds).toBe(1); // chip 移除
    expect(p.state).toBe(StreamState.STREAM_TEXT);
    expect(calls.tokens).toEqual(['订单']);
  });

  it('done 记录 usage', () => {
    const { p, calls } = makeProcessor();
    p.processEvent({ event: 'done', data: { finish_reason: 'stop', usage: { total_tokens: 5 } } });
    expect(calls.done).toEqual([['stop', { total_tokens: 5 }]]);
    expect(p.state).toBe(StreamState.DONE);
  });

  it('error 显示 message（任意态进入）', () => {
    const { p, calls } = makeProcessor();
    p.processEvent({ event: 'error', data: { error: { code: 'X', message: '出错了' } } });
    expect(calls.errors).toEqual([['X', '出错了']]);
    expect(p.state).toBe(StreamState.ERROR);
  });

  it('心跳/空帧跳过不回调', () => {
    const { p, calls } = makeProcessor();
    p.processEvent({ event: 'message', data: null });
    expect(calls.tokens).toEqual([]);
  });

  it('card 事件回调 onCard', () => {
    const cards = [];
    const p = new StreamProcessor({ onCard: (tool, result) => cards.push([tool, result]) });
    p.processEvent({ event: 'card', data: { tool: 'query_order', result: { status: 'FOUND' } } });
    expect(cards).toEqual([['query_order', { status: 'FOUND' }]]);
  });
});


describe('createTokenBuffer rAF 节流', () => {
  it('合并多个 token 一次上屏', () => {
    let queue = [];
    const raf = (cb) => queue.push(cb);
    const rendered = [];
    const buf = createTokenBuffer((t) => rendered.push(t), raf);
    buf.append('你');
    buf.append('好');
    expect(rendered).toEqual([]); // 未 fire rAF
    queue.shift()();              // fire rAF
    expect(rendered).toEqual(['你好']); // 合并一次渲染
  });

  it('flush 立即渲染残留', () => {
    let queue = [];
    const raf = (cb) => queue.push(cb);
    const rendered = [];
    const buf = createTokenBuffer((t) => rendered.push(t), raf);
    buf.append('残');
    buf.flush();
    expect(rendered).toEqual(['残']);
  });
});
