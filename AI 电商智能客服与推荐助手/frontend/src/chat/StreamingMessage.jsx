// 流式消息气泡：TOOL_CALLING 显示占位 chip（spinner），DONE 后整体渲染（markdown 由上层渲染）。
import React from 'react';
import { Spin, Tag } from 'antd';
import { StreamState } from './stream-processor.js';
import { TOOL_NAMES } from '../config/labels.js';

export function StreamingMessage({ text, toolCall, state, error, usage }) {
  if (toolCall) {
    return (
      <div className="msg msg-tool" data-testid="tool-chip">
        <Tag color="processing"><Spin size="small" /> 🔧 正在调用 {TOOL_NAMES[toolCall] || toolCall}…</Tag>
      </div>
    );
  }
  if (state === StreamState.ERROR) {
    return <div className="msg msg-error" data-testid="stream-error">{error}</div>;
  }
  if (state === StreamState.DONE) {
    return <div className="msg msg-assistant" data-testid="assistant-done">{text}</div>;
  }
  return <div className="msg msg-assistant" data-testid="assistant-text">{text}</div>;
}
