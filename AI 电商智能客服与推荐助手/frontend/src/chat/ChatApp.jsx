// 多会话对话应用：会话管理 + 当前会话视图（key 切换保证消息流独立）。
import React, { useState } from 'react';
import { ChatView } from './ChatView.jsx';
import { SessionList } from './SessionList.jsx';

export function ChatApp({ sendMessage }) {
  const [sessions, setSessions] = useState([{ id: 's1', summary: '' }]);
  const [activeId, setActiveId] = useState('s1');

  const newSession = () => {
    const id = `s${sessions.length + 1}`;
    setSessions([...sessions, { id, summary: '' }]);
    setActiveId(id);
  };

  const deleteSession = (id) => {
    setSessions(sessions.filter((s) => s.id !== id));
    if (id === activeId && sessions.length > 1) setActiveId(sessions[0].id);
  };

  return (
    <div className="chat-app">
      <SessionList
        sessions={sessions}
        activeId={activeId}
        onSelect={setActiveId}
        onNew={newSession}
        onDelete={deleteSession}
      />
      <ChatView key={activeId} sessionId={activeId} sendMessage={sendMessage} />
    </div>
  );
}
