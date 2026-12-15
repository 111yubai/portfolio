// 主对话界面：消息列表（自动滚动）+ 输入框。
import React, { useRef } from 'react';
import { ChatInput } from './ChatInput.jsx';
import { MessageBubble } from './MessageBubble.jsx';
import { useAutoScroll } from './useAutoScroll.js';
import { useChat } from './useChat.js';

export function ChatView({ sessionId, sendMessage }) {
  const { messages, send, stop, retry, sending } = useChat(sessionId, sendMessage);
  const listRef = useRef(null);
  const { onScroll } = useAutoScroll(listRef, messages.length);

  return (
    <div className="chat-view">
      <div ref={listRef} className="chat-messages" onScroll={onScroll} data-testid="message-list">
        {messages.map((m) => <MessageBubble key={m.id} message={m} onRetry={retry} />)}
      </div>
      <ChatInput onSend={send} sending={sending} onStop={stop} />
    </div>
  );
}
