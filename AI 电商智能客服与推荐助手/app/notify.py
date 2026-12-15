"""通知分发系统：单一入口 dispatch，适配器模式，幂等 + 重试 + 死信 + 脱敏。

- 渠道：站内收件箱 / Email；投递语义至少一次；
- 幂等键 = 事件 ID（站内 (event_id, user_id) 唯一）；
- 失败重试 3 次指数退避，重试耗尽进死信，不静默丢；
- 敏感信息脱敏后再推送。
"""
from __future__ import annotations

import os
import re
import time
from typing import Callable, Optional

from sqlalchemy import select

from .models import Notification


# ---------- 敏感信息脱敏 ----------

def redact(text: str) -> str:
    """脱敏：手机号、邮箱等。"""
    text = re.sub(r"\b1[3-9]\d{9}\b", "***", text or "")
    text = re.sub(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b", "***@***", text or "")
    return text


class NoBinding(Exception):
    """收件人无该渠道绑定。"""


# ---------- 渠道适配器 ----------

class ChannelAdapter:
    name = "channel"

    def is_enabled(self) -> bool:
        return True

    def send(self, session, recipient_id: int, notification: dict) -> bool:
        """发送一条通知。成功 True；失败抛异常；无绑定抛 NoBinding。"""
        raise NotImplementedError


class InboxAdapter(ChannelAdapter):
    """站内收件箱（主渠道，保证不丢）。"""
    name = "inbox"

    def send(self, session, recipient_id: int, notification: dict) -> bool:
        rec = Notification(
            event_id=notification["event_id"], user_id=recipient_id,
            title=notification["title"], content=notification["content"], status="unread",
        )
        session.add(rec)
        session.commit()
        return True


class EmailAdapter(ChannelAdapter):
    """Email 渠道（可配置开关 + 可注入 sender 供测试；默认走真实 SMTP）。"""
    name = "email"

    def __init__(self, enabled: bool = True, sender: Optional[Callable] = None,
                 lookup_email: Optional[Callable] = None):
        self._enabled = enabled
        self._sender = sender or build_smtp_sender(lookup_email)
        self._lookup_email = lookup_email
        self.sent = []          # 已发送记录（测试断言）
        self.attempts = 0       # 发送尝试次数（测试断言重试）

    def is_enabled(self) -> bool:
        return self._enabled

    def send(self, session, recipient_id: int, notification: dict) -> bool:
        if self._lookup_email is not None and self._lookup_email(recipient_id) is None:
            raise NoBinding(f"收件人 {recipient_id} 无 Email 绑定")
        self.attempts += 1
        ok = self._sender(recipient_id, notification)
        if ok:
            self.sent.append({"user": recipient_id, "event": notification["event_id"]})
        return ok


def _smtp_send(host: str, port: int, username: str, password: str, email: str, notification: dict) -> None:
    """真实 SMTP 发送（标准 smtplib + starttls）。"""
    import smtplib
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["Subject"] = notification.get("title", "")
    msg["From"] = username or "no-reply@example.com"
    msg["To"] = email
    msg.set_content(notification.get("content", ""))
    with smtplib.SMTP(host, port, timeout=10) as server:
        server.starttls()
        if username and password:
            server.login(username, password)
        server.send_message(msg)


def build_smtp_sender(lookup_email: Optional[Callable] = None) -> Callable:
    """构建默认 Email 发送器：配置了 SMTP_HOST 用真实 SMTP，否则 no-op（本地/测试）。"""
    host = os.getenv("SMTP_HOST", "")
    if not host:
        return lambda uid, n: True  # 未配置 SMTP → 演示/测试 no-op，不真正发信
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USERNAME", "")
    password = os.getenv("SMTP_PASSWORD", "")

    def sender(recipient_id: int, notification: dict) -> bool:
        email = lookup_email(recipient_id) if lookup_email else None
        if not email:
            raise NoBinding(f"收件人 {recipient_id} 无 Email 绑定")
        _smtp_send(host, port, username, password, email, notification)
        return True

    return sender


# ---------- 分发器 ----------

class NotificationDispatcher:
    """单一分发入口：业务事件统一走 dispatch。"""

    def __init__(self, adapters: Optional[list] = None, max_retries: int = 3, backoff_base: float = 2.0):
        self.adapters = adapters or [InboxAdapter(), EmailAdapter()]
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.dead_letters = []   # 死信记录
        self.skips = []          # 跳过记录（无绑定/幂等）

    # ---------- 站内收件箱操作 ----------
    @staticmethod
    def unread_count(session, user_id: int) -> int:
        return session.execute(
            select(Notification).where(Notification.user_id == user_id, Notification.status == "unread")
        ).scalars().all().__len__()

    @staticmethod
    def mark_read(session, notification_id: int) -> dict:
        rec = session.get(Notification, notification_id)
        if rec is None:
            return {"error": f"通知 {notification_id} 不存在"}
        rec.status = "read"
        session.commit()
        return {"notification_id": notification_id, "status": "read"}

    @staticmethod
    def list_inbox(session, user_id: int, page: int = 1, page_size: int = 20) -> dict:
        base = select(Notification).where(Notification.user_id == user_id).order_by(Notification.id.desc())
        total = len(session.execute(base).scalars().all())
        items = session.execute(base.offset((page - 1) * page_size).limit(page_size)).scalars().all()
        return {
            "total": total, "page": page, "page_size": page_size,
            "items": [{"id": n.id, "event_id": n.event_id, "title": n.title,
                       "content": n.content, "status": n.status} for n in items],
        }

    # ---------- 分发 ----------
    def dispatch(self, session, event: dict, recipients: list) -> dict:
        """单一分发入口。event = {event_id, title, content}；recipients = [user_id]。"""
        event_id = event.get("event_id", "")
        title = event.get("title", "")
        content = redact(event.get("content", "") or "")
        notification = {"event_id": event_id, "title": title, "content": content}

        results = []
        for uid in recipients:
            # 幂等：同 (event_id, uid) 已落库 → 跳过
            if self._already_dispatched(session, event_id, uid):
                self.skips.append({"user": uid, "event": event_id, "reason": "幂等重复"})
                results.append({"user": uid, "status": "skipped", "reason": "幂等重复"})
                continue

            # 主渠道站内（保证不丢）
            if not self._send_with_retry(self._inbox(), session, uid, notification):
                self.dead_letters.append({"event_id": event_id, "user": uid, "channel": "inbox"})
                results.append({"user": uid, "status": "dead_letter", "channel": "inbox"})
                continue
            results.append({"user": uid, "status": "sent", "channel": "inbox"})

            # 其他渠道（Email 等）
            for adapter in self.adapters:
                if adapter.name == "inbox":
                    continue
                if not adapter.is_enabled():
                    results.append({"user": uid, "status": "disabled", "channel": adapter.name})
                    continue
                try:
                    ok = self._send_with_retry(adapter, session, uid, notification)
                except NoBinding as e:
                    self.skips.append({"user": uid, "event": event_id, "reason": str(e)})
                    results.append({"user": uid, "status": "skipped", "channel": adapter.name, "reason": "无绑定"})
                    continue
                if ok:
                    results.append({"user": uid, "status": "sent", "channel": adapter.name})
                else:
                    self.dead_letters.append({"event_id": event_id, "user": uid, "channel": adapter.name})
                    results.append({"user": uid, "status": "dead_letter", "channel": adapter.name})
        return {"results": results}

    # ---------- 内部 ----------
    def _inbox(self) -> ChannelAdapter:
        for a in self.adapters:
            if a.name == "inbox":
                return a
        return InboxAdapter()

    def _already_dispatched(self, session, event_id: str, user_id: int) -> bool:
        return session.execute(
            select(Notification).where(Notification.event_id == event_id, Notification.user_id == user_id)
        ).scalar_one_or_none() is not None

    def _send_with_retry(self, adapter: ChannelAdapter, session, uid, notification) -> bool:
        for attempt in range(self.max_retries):
            try:
                if adapter.send(session, uid, notification):
                    return True
            except NoBinding:
                raise
            except Exception:
                pass
            if attempt < self.max_retries - 1:
                time.sleep(self.backoff_base ** attempt)  # 指数退避
        return False
