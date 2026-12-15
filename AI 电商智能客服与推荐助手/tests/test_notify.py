"""通知分发系统测试：双渠道 / 幂等 / 降级 / 重试 / 死信 / 脱敏 / 收件箱。"""
from __future__ import annotations

from app.enums import UserRole
from app.models import User
from app.notify import (
    EmailAdapter,
    InboxAdapter,
    NotificationDispatcher,
    redact,
)


def _seed_user(session) -> int:
    u = User(username="alice", password_hash="x", role=UserRole.customer)
    session.add(u)
    session.commit()
    return u.id


# ---------- 发送：站内 + Email 都收到 ----------

def test_send_both_channels(session):
    uid = _seed_user(session)
    email = EmailAdapter()
    disp = NotificationDispatcher(adapters=[InboxAdapter(), email])
    r = disp.dispatch(session, {"event_id": "evt1", "title": "订单发货", "content": "已发货"}, [uid])
    assert any(x["channel"] == "inbox" and x["status"] == "sent" for x in r["results"])
    assert any(x["channel"] == "email" and x["status"] == "sent" for x in r["results"])
    assert len(email.sent) == 1
    assert disp.unread_count(session, uid) == 1


# ---------- 幂等：同 key 两次只落一条 ----------

def test_idempotent(session):
    uid = _seed_user(session)
    email = EmailAdapter()
    disp = NotificationDispatcher(adapters=[InboxAdapter(), email])
    disp.dispatch(session, {"event_id": "evt1", "title": "t", "content": "c"}, [uid])
    r2 = disp.dispatch(session, {"event_id": "evt1", "title": "t", "content": "c"}, [uid])
    assert any(x["status"] == "skipped" for x in r2["results"])
    assert disp.unread_count(session, uid) == 1   # 只落一条
    assert len(email.sent) == 1                   # 邮箱也只发一次


# ---------- 渠道降级：Email 关 → 站内仍收到 ----------

def test_channel_degrade(session):
    uid = _seed_user(session)
    email = EmailAdapter(enabled=False)
    disp = NotificationDispatcher(adapters=[InboxAdapter(), email])
    r = disp.dispatch(session, {"event_id": "evt1", "title": "t", "content": "c"}, [uid])
    assert any(x["channel"] == "inbox" and x["status"] == "sent" for x in r["results"])
    assert any(x["channel"] == "email" and x["status"] == "disabled" for x in r["results"])
    assert disp.unread_count(session, uid) == 1   # 不丢消息


# ---------- 重试：首次失败 → 重试后成功 ----------

def test_retry(session):
    uid = _seed_user(session)
    calls = {"n": 0}

    def flaky_sender(uid2, n):
        calls["n"] += 1
        return calls["n"] > 1  # 首次失败，之后成功

    email = EmailAdapter(sender=flaky_sender)
    disp = NotificationDispatcher(adapters=[InboxAdapter(), email], backoff_base=0.0)
    r = disp.dispatch(session, {"event_id": "evt1", "title": "t", "content": "c"}, [uid])
    assert any(x["channel"] == "email" and x["status"] == "sent" for x in r["results"])
    assert calls["n"] == 2  # 首次失败 + 1 次重试成功


# ---------- 死信：重试耗尽不静默丢 ----------

def test_dead_letter(session):
    uid = _seed_user(session)
    email = EmailAdapter(sender=lambda u, n: False)  # 一直失败
    disp = NotificationDispatcher(adapters=[InboxAdapter(), email], backoff_base=0.0)
    r = disp.dispatch(session, {"event_id": "evt1", "title": "t", "content": "c"}, [uid])
    assert any(x["channel"] == "email" and x["status"] == "dead_letter" for x in r["results"])
    assert disp.dead_letters
    assert disp.unread_count(session, uid) == 1  # 站内仍收到，不丢


# ---------- 脱敏 ----------

def test_redact():
    text = "手机号 13812345678，邮箱 alice@example.com"
    r = redact(text)
    assert "13812345678" not in r
    assert "alice@example.com" not in r


# ---------- 收件人无绑定 → 跳过并记录 ----------

def test_no_binding_skip(session):
    uid = _seed_user(session)
    email = EmailAdapter(lookup_email=lambda u: None)  # 无 Email 绑定
    disp = NotificationDispatcher(adapters=[InboxAdapter(), email])
    r = disp.dispatch(session, {"event_id": "evt1", "title": "t", "content": "c"}, [uid])
    assert any(x["channel"] == "email" and x["status"] == "skipped" for x in r["results"])
    assert disp.skips
    assert disp.unread_count(session, uid) == 1  # 站内仍收到


# ---------- 收件箱：未读计数 / 已读 / 分页 ----------

def test_inbox_operations(session):
    uid = _seed_user(session)
    disp = NotificationDispatcher()
    for i in range(3):
        disp.dispatch(session, {"event_id": f"evt{i}", "title": f"t{i}", "content": "c"}, [uid])
    assert disp.unread_count(session, uid) == 3

    page = disp.list_inbox(session, uid, page=1, page_size=2)
    assert page["total"] == 3 and len(page["items"]) == 2

    disp.mark_read(session, page["items"][0]["id"])
    assert disp.unread_count(session, uid) == 2
