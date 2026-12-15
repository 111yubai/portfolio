// SSE 帧解析测试：粘包 / 多字节 / 心跳 / event 缺省 / 多行 data。
import { describe, it, expect } from 'vitest';

import { createSSEDecoder, parseSSEFrame } from '../src/chat/sse-parser.js';


describe('SSE 帧解析', () => {
  it('正常帧：event + data', () => {
    const p = parseSSEFrame('event: message\ndata: {"delta":{"content":"你"}}');
    expect(p.event).toBe('message');
    expect(p.data).toEqual({ delta: { content: '你' } });
  });

  it('粘包：一帧拆两个 chunk，拼接不丢字不重复', () => {
    const dec = createSSEDecoder();
    const full = 'event: message\ndata: {"delta":{"content":"你好"}}\n\n';
    const chunk1 = new TextEncoder().encode(full.slice(0, 12));
    const chunk2 = new TextEncoder().encode(full.slice(12));
    const frames = [...dec.push(chunk1), ...dec.push(chunk2), ...dec.flush()];
    const parsed = frames.map(parseSSEFrame).filter((f) => f.data !== null);
    expect(parsed).toHaveLength(1);
    expect(parsed[0].data.delta.content).toBe('你好');
  });

  it('多字节 UTF-8 截断不产生乱码', () => {
    const dec = createSSEDecoder();
    const text = 'data: {"delta":{"content":"你好"}}\n\n';
    const bytes = new TextEncoder().encode(text);
    const byteIdx = new TextEncoder().encode(text.slice(0, text.indexOf('你'))).length;
    const chunk1 = bytes.slice(0, byteIdx + 1); // 切在「你」的第 1 字节后
    const chunk2 = bytes.slice(byteIdx + 1);
    const frames = [...dec.push(chunk1), ...dec.push(chunk2), ...dec.flush()];
    const parsed = frames.map(parseSSEFrame).filter((f) => f.data !== null);
    expect(parsed[0].data.delta.content).toBe('你好');
  });

  it('心跳注释帧跳过（data null）', () => {
    const p = parseSSEFrame(': ping');
    expect(p.data).toBe(null);
  });

  it('event 缺省当 message', () => {
    const p = parseSSEFrame('data: {"delta":{"content":"x"}}');
    expect(p.event).toBe('message');
  });

  it('data 多行用换行连接后 JSON.parse', () => {
    const p = parseSSEFrame('event: message\ndata: {"a":\ndata: 1}');
    expect(p.data).toEqual({ a: 1 });
  });
});
