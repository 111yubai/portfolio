// 会话侧栏：列表 + 新建 + 删除。数据由 ChatPage 拉取（GET /v1/chat/sessions）。
import React from 'react';
import { Button, Empty, Tooltip } from 'antd';
import { PlusOutlined, DeleteOutlined, MessageOutlined } from '@ant-design/icons';

function formatTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  if (sameDay) {
    return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
  }
  return d.toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' });
}

export function ChatSessionPanel({ sessions, activeId, onSelect, onNew, onDelete, loading }) {
  return (
    <aside className="chat-session-panel">
      <div className="chat-session-head">
        <span className="chat-session-title">会话</span>
        <Button size="small" type="primary" icon={<PlusOutlined />} onClick={onNew} data-testid="new-session">
          新建
        </Button>
      </div>
      <div className="chat-session-list">
        {loading ? (
          <div className="chat-session-empty">加载中…</div>
        ) : sessions.length === 0 ? (
          <div className="chat-session-empty">
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无会话" />
          </div>
        ) : (
          sessions.map((s) => (
            <div
              key={s.session_id}
              className={s.session_id === activeId ? 'chat-session-item active' : 'chat-session-item'}
              onClick={() => onSelect(s.session_id)}
            >
              <MessageOutlined className="chat-session-icon" />
              <div className="chat-session-meta">
                <div className="chat-session-name">{s.title || '新对话'}</div>
                <div className="chat-session-time">{formatTime(s.started_at)}</div>
              </div>
              <Tooltip title="删除">
                <Button
                  size="small"
                  type="text"
                  className="chat-session-del"
                  icon={<DeleteOutlined />}
                  onClick={(e) => { e.stopPropagation(); onDelete(s.session_id); }}
                />
              </Tooltip>
            </div>
          ))
        )}
      </div>
    </aside>
  );
}
