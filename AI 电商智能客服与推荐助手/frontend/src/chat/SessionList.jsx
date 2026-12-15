// 会话列表：新建 / 切换 / 删除，带最后一条消息摘要。
import React from 'react';
import { Button } from 'antd';

export function SessionList({ sessions, activeId, onSelect, onNew, onDelete }) {
  return (
    <div className="session-list">
      {sessions.map((s) => (
        <div key={s.id} className={s.id === activeId ? 'session active' : 'session'}>
          <button className="session-title" data-testid={`session-${s.id}`} onClick={() => onSelect(s.id)}>
            {s.summary || s.id}
          </button>
          <Button size="small" data-testid={`delete-${s.id}`} onClick={() => onDelete(s.id)}>删除</Button>
        </div>
      ))}
      <Button data-testid="new-session" onClick={onNew}>新建会话</Button>
    </div>
  );
}
