"""会话检查点：持久化对话状态（AgentSession + AgentMessage），支持断点续聊。"""
from __future__ import annotations

from sqlalchemy import delete, select

from ..enums import MessageRole, SessionStatus
from ..models import AgentMessage, AgentSession


def save_checkpoint(session, session_id: str, user_id: int, messages, status: str = "active") -> str:
    """持久化对话消息（幂等：同 session_id 覆盖）。messages 为 [{role, content}] 或 [str]。"""
    sess = session.execute(
        select(AgentSession).where(AgentSession.session_id == session_id)
    ).scalar_one_or_none()
    if sess is None:
        sess = AgentSession(session_id=session_id, user_id=user_id, status=SessionStatus(status))
        session.add(sess)
        session.flush()
    else:
        sess.status = SessionStatus(status)
    sess.message_count = len(messages)

    session.execute(delete(AgentMessage).where(AgentMessage.session_id == sess.id))
    for i, m in enumerate(messages):
        if isinstance(m, dict):
            role, content = m.get("role", "user"), m.get("content", "")
        else:
            role, content = "user", str(m)
        session.add(AgentMessage(session_id=sess.id, seq=i, role=MessageRole(role), content=content))
    session.commit()
    return session_id


def load_checkpoint(session, session_id: str):
    """加载对话消息（断点续聊）；无记录返回空列表，不报错。"""
    sess = session.execute(
        select(AgentSession).where(AgentSession.session_id == session_id)
    ).scalar_one_or_none()
    if sess is None:
        return []
    msgs = session.execute(
        select(AgentMessage)
        .where(AgentMessage.session_id == sess.id)
        .order_by(AgentMessage.seq)
    ).scalars().all()
    return [{"role": m.role.value, "content": m.content} for m in msgs]
