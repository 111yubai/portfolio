// 智能客服页（外壳）：会话侧栏 + 当前会话视图（历史加载 + 流式对话）。
// 会话按当前登录用户隔离（后端 /v1/chat/sessions 按 user_id 过滤）。
import React, { useCallback, useEffect, useState } from 'react';
import { useAuth } from '../state/auth.jsx';
import { ChatSessionPanel } from '../chat/ChatSessionPanel.jsx';
import { ChatSessionView } from '../chat/ChatSessionView.jsx';

// 后端历史消息 → 前端消息形态（tool 消息还原为富卡片，system 折叠为 assistant）。
export function mapHistory(items) {
  return (items || [])
    .map((m) => {
      if (m.role === 'tool') {
        let result;
        try {
          result = JSON.parse(m.content);
        } catch {
          result = { raw: m.content };
        }
        return { role: 'card', tool: m.tool_name, result };
      }
      if (m.role === 'system') return { role: 'assistant', content: m.content };
      return { role: m.role, content: m.content };
    })
    .filter((m) => m.role === 'user' || m.role === 'assistant' || m.role === 'card');
}

function newSessionId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID();
  return `s-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function ChatPage() {
  const { client } = useAuth();
  const [sessions, setSessions] = useState([]);
  // 初始即给一个会话 id，保证输入框立刻渲染；随后按后端会话列表校正。
  const [activeId, setActiveId] = useState(() => newSessionId());
  const [history, setHistory] = useState({}); // session_id -> 已加载历史消息
  const [loading, setLoading] = useState(true);

  const loadSessions = useCallback(async () => {
    try {
      const d = await client.request('GET', '/v1/chat/sessions');
      return (d && d.items) || [];
    } catch {
      return [];
    }
  }, [client]);

  // 选中会话：先拉历史，再切 activeId —— 保证视图挂载时就带上历史（不再闪「打招呼页」）。
  const selectSession = useCallback(async (id) => {
    let msgs = [];
    try {
      const d = await client.request('GET', `/v1/chat/sessions/${id}/messages`);
      msgs = mapHistory((d && d.items) || []);
    } catch {
      /* 加载失败按空处理 */
    }
    setHistory((h) => ({ ...h, [id]: msgs }));
    setActiveId(id);
  }, [client]);

  useEffect(() => {
    (async () => {
      const items = await loadSessions();
      setSessions(items);
      setLoading(false);
      if (items.length) {
        await selectSession(items[0].session_id);
      }
    })();
  }, [loadSessions, selectSession]);

  const newSession = useCallback(() => {
    const id = newSessionId();
    setSessions((s) => [{ session_id: id, title: '', message_count: 0, started_at: new Date().toISOString() }, ...s]);
    setActiveId(id);
    setHistory((h) => ({ ...h, [id]: [] }));
  }, []);

  const deleteSession = useCallback(async (id) => {
    try {
      await client.request('DELETE', `/v1/chat/sessions/${id}`);
    } catch {
      /* 已不存在则忽略 */
    }
    const next = sessions.filter((s) => s.session_id !== id);
    setSessions(next);
    setHistory((h) => {
      const n = { ...h };
      delete n[id];
      return n;
    });
    if (id === activeId) {
      if (next.length) {
        await selectSession(next[0].session_id);
      } else {
        newSession();
      }
    }
  }, [client, sessions, activeId, selectSession, newSession]);

  const onTurnEnd = useCallback(() => {
    // 一轮对话结束后刷新会话列表（更新标题/时间/条数）
    loadSessions().then(setSessions);
  }, [loadSessions]);

  return (
    <div className="chat-app">
      <ChatSessionPanel
        sessions={sessions}
        activeId={activeId}
        onSelect={selectSession}
        onNew={newSession}
        onDelete={deleteSession}
        loading={loading}
      />
      {activeId && (
        <ChatSessionView
          key={activeId}
          sessionId={activeId}
          initialMessages={history[activeId] || []}
          onTurnEnd={onTurnEnd}
        />
      )}
    </div>
  );
}
