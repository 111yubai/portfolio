// 输入框：发送 / 回车 / 空输入禁用 / 发送中 loading / 停止生成。
import React, { useState } from 'react';
import { Button, Input } from 'antd';

export function ChatInput({ onSend, sending, onStop }) {
  const [text, setText] = useState('');
  const disabled = !text.trim() || sending;

  const submit = () => {
    if (disabled) return;
    onSend(text);
    setText(''); // 清空输入框
  };

  return (
    <div className="chat-input">
      <Input.TextArea
        value={text}
        onChange={(e) => setText(e.target.value)}
        onPressEnter={(e) => { if (!e.shiftKey) { e.preventDefault(); submit(); } }}
        placeholder="输入消息..."
        autoSize={{ minRows: 1, maxRows: 4 }}
      />
      {sending ? (
        <Button data-testid="stop-btn" onClick={onStop}>停止</Button>
      ) : (
        <Button type="primary" data-testid="send-btn" disabled={disabled} onClick={submit}>发送</Button>
      )}
    </div>
  );
}
