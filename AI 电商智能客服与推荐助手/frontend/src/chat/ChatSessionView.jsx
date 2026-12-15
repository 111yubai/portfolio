// 单会话对话视图：消息流（含历史）+ 输入框 + 审批门 + 转人工。
// 由 ChatPage 用 key={sessionId} 按会话挂载，切换会话即隔离消息流。
import React, { useRef, useState } from 'react';
import { Alert, Button, message } from 'antd';
import { postChatResume, postChatStream } from '../api/stream.mjs';
import { readStream } from './sse-parser.js';
import { useStreamingChat } from './useStreamingChat.js';
import { MessageBubble } from './MessageBubble.jsx';
import { StreamingMessage } from './StreamingMessage.jsx';
import { ChatInput } from './ChatInput.jsx';
import { ChatEmpty } from './ChatEmpty.jsx';
import { useAutoScroll } from './useAutoScroll.js';
import { useAuth } from '../state/auth.jsx';

export function ChatSessionView({ sessionId, initialMessages, onTurnEnd }) {
  const { user, client } = useAuth();
  const chat = useStreamingChat({ postStream: postChatStream, sessionId, initialMessages });
  const listRef = useRef(null);
  const [approving, setApproving] = useState(false);
  useAutoScroll(listRef, chat.messages.length + (chat.sending ? 1 : 0));

  const isApprover = user && (user.role === 'agent' || user.role === 'admin');
  const isCustomer = user && user.role === 'customer';

  const resume = async () => {
    if (!chat.awaitingApproval) return;
    setApproving(true);
    try {
      await client.request('POST', '/v1/chat/approve', null, {
        gate_id: chat.awaitingApproval.gate_id,
        decision: 'approve',
      });
      const controller = new AbortController();
      const resp = await postChatResume({ sessionId, signal: controller.signal });
      const parts = [];
      await readStream(resp.body, ({ event, data }) => {
        if (event === 'message' && data && data.delta && data.delta.content) parts.push(data.delta.content);
      });
      chat.appendAssistant(parts.join(''));
      chat.clearApproval();
    } catch (e) {
      message.error((e && e.message) || '审批/续跑失败');
    } finally {
      setApproving(false);
    }
  };

  const handoff = async () => {
    try {
      await client.request('POST', '/v1/chat/handoff', null, { session_id: sessionId });
      message.success('已转人工，请等待客服接入');
    } catch (e) {
      message.error((e && e.message) || '转人工失败');
    }
  };

  const handleSend = async (text) => {
    const ok = await chat.send(text);
    if (onTurnEnd) onTurnEnd();
    return ok;
  };

  return (
    <div className="chat-view">
      {chat.awaitingApproval && (
        <Alert
          type="warning"
          showIcon
          className="chat-approval"
          message={`工具「${chat.awaitingApproval.tool}」需要人工审批`}
          action={isApprover ? (
            <Button size="small" type="primary" loading={approving} onClick={resume}>批准并继续</Button>
          ) : (
            <span>等待客服审批</span>
          )}
        />
      )}
      <div ref={listRef} className="chat-messages" data-testid="message-list">
        {chat.messages.length === 0 && !chat.sending ? (
          <ChatEmpty role={user ? user.role : 'customer'} onPick={handleSend} />
        ) : (
          <>
            {chat.messages.map((m) => (
              <MessageBubble key={m.id} message={m} onRetry={chat.retry} />
            ))}
            {chat.sending && (
              <StreamingMessage
                text={chat.assistantText}
                toolCall={chat.toolCall}
                state={chat.streamState}
              />
            )}
          </>
        )}
      </div>
      <ChatInput onSend={handleSend} sending={chat.sending} onStop={chat.stop} />
      {isCustomer && (
        <div className="chat-footer">
          <Button size="small" onClick={handoff}>转人工</Button>
        </div>
      )}
    </div>
  );
}
