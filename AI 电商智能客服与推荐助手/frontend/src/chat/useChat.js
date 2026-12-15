// 消息状态管理：发送 / 流式 / 停止 / 重试。会话隔离（每实例独立消息流）。
import { useRef, useState } from 'react';

export function useChat(sessionId, sendMessage) {
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const abortRef = useRef(null);
  const idRef = useRef(0);

  const send = async (text) => {
    const trimmed = String(text || '').trim();
    if (!trimmed || sending) return false; // 空输入 / 发送中 → 禁用
    setSending(true);
    const uid = ++idRef.current;
    setMessages((prev) => [...prev, { id: uid, role: 'user', content: trimmed }]);

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const reply = await sendMessage({ sessionId, message: trimmed, signal: controller.signal });
      setMessages((prev) => [...prev, { id: ++idRef.current, role: 'assistant', content: reply }]);
      return true;
    } catch (e) {
      const aborted = e && (e.name === 'AbortError' || e.code === 'ERR_CANCELED');
      if (!aborted) {
        setMessages((prev) => [...prev, {
          id: ++idRef.current, role: 'error',
          content: (e && e.message) || '发送失败', retryText: trimmed,
        }]);
      }
      return false;
    } finally {
      setSending(false);
      abortRef.current = null;
    }
  };

  const stop = () => {
    if (abortRef.current) abortRef.current.abort();
  };

  const retry = (errMsg) => send(errMsg.retryText);

  return { messages, send, stop, retry, sending };
}
