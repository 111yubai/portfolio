// 流式后端适配：POST /v1/chat（SSE），返回 Response（body 为 ReadableStream）。
// 用原生 fetch（非 axios）以便拿到可读流；token 从 localStorage 注入。
import { BASE_URL, TOKEN_KEY } from './client.mjs';

export function postChatStream({ sessionId, message, signal }) {
  let token = null;
  try {
    token = localStorage.getItem(TOKEN_KEY);
  } catch {
    token = null;
  }
  return fetch(`${BASE_URL}/v1/chat`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ message, session_id: sessionId || 'default' }),
    signal,
  }).then((res) => {
    if (!res.ok) throw new Error(`请求失败（${res.status}）`);
    return res;
  });
}

// 审批通过后，按 session_id 续跑流式（POST /v1/chat/resume，SSE）
export function postChatResume({ sessionId, signal }) {
  let token = null;
  try {
    token = localStorage.getItem(TOKEN_KEY);
  } catch {
    token = null;
  }
  return fetch(`${BASE_URL}/v1/chat/resume`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ session_id: sessionId || 'default' }),
    signal,
  }).then((res) => {
    if (!res.ok) throw new Error(`请求失败（${res.status}）`);
    return res;
  });
}
