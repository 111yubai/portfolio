// 流式对话编排：把 useChatStream 的「当前一条流」接到会话消息历史。
// postStream({ sessionId, message, signal }) -> Response（body 为 SSE 流）。
import { useCallback, useRef, useState } from 'react';
import { StreamState } from './stream-processor.js';
import { useChatStream } from './useChatStream.js';

export function useStreamingChat({ postStream, sessionId = 'default', initialMessages = [] }) {
  // 历史消息：每个元素 { role, content, tool?, result? }，补上递增 id 后作为初始状态。
  const [messages, setMessages] = useState(() => initialMessages.map((m, i) => ({ id: i + 1, ...m })));
  const [sending, setSending] = useState(false);
  const pendingRef = useRef({ message: '' });
  const idRef = useRef(initialMessages.length);

  // 流结束时提交卡片 / assistant / error 消息到历史
  const onFinish = useCallback(({ text, state, error, cards }) => {
    const cardMsgs = (cards || []).map((c) => ({ id: ++idRef.current, role: 'card', tool: c.tool, result: c.result }));
    if (cardMsgs.length) {
      setMessages((prev) => [...prev, ...cardMsgs]);
    }
    if (state === StreamState.ERROR) {
      if (error) {
        setMessages((prev) => [
          ...prev,
          { id: ++idRef.current, role: 'error', content: error, retryText: pendingRef.current.message },
        ]);
      }
    } else if (text) {
      setMessages((prev) => [...prev, { id: ++idRef.current, role: 'assistant', content: text }]);
    }
  }, []);

  const fetchStream = useCallback(
    ({ signal }) => postStream({ sessionId, message: pendingRef.current.message, signal }),
    [postStream, sessionId]
  );

  const stream = useChatStream({ fetchStream, onFinish });

  const send = useCallback(
    async (text) => {
      const trimmed = String(text || '').trim();
      if (!trimmed || sending) return false;
      setSending(true);
      pendingRef.current = { message: trimmed };
      setMessages((prev) => [...prev, { id: ++idRef.current, role: 'user', content: trimmed }]);
      await stream.start(trimmed);
      setSending(false);
      return true;
    },
    [sending, stream]
  );

  const stop = useCallback(() => stream.stop(), [stream]);
  const retry = useCallback((m) => send((m && m.retryText) || (m && m.content) || ''), [send]);

  // 续跑（审批通过后）把结果追加为 assistant 消息
  const appendAssistant = useCallback((text) => {
    if (text) setMessages((prev) => [...prev, { id: ++idRef.current, role: 'assistant', content: text }]);
  }, []);

  return {
    messages,
    send,
    stop,
    retry,
    sending,
    assistantText: stream.assistantText,
    toolCall: stream.toolCall,
    streamState: stream.state,
    awaitingApproval: stream.awaitingApproval,
    appendAssistant,
    clearApproval: stream.clearAwaitingApproval,
  };
}
