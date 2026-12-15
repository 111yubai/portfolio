// 流式后端适配测试：POST /v1/chat 参数 + token + 非 2xx 抛错。
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { postChatStream } from '../src/api/stream.mjs';

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('postChatStream', () => {
  it('POST /v1/chat 带 message/session_id 与 Authorization', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, body: null });
    global.fetch = fetchMock;
    localStorage.setItem('token', 'tok123');

    await postChatStream({ sessionId: 's1', message: '你好', signal: new AbortController().signal });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, opts] = fetchMock.mock.calls[0];
    expect(url).toContain('/v1/chat');
    expect(JSON.parse(opts.body)).toEqual({ message: '你好', session_id: 's1' });
    expect(opts.headers.Authorization).toBe('Bearer tok123');
  });

  it('无 sessionId 时回退 default', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, body: null });
    global.fetch = fetchMock;
    await postChatStream({ message: 'x' });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).session_id).toBe('default');
  });

  it('非 2xx 抛错', async () => {
    global.fetch = vi.fn().mockResolvedValue({ ok: false, status: 500 });
    await expect(postChatStream({ sessionId: 's1', message: 'x' })).rejects.toThrow(/500/);
  });
});
