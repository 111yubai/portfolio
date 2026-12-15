"""真实依赖替换测试：通知分发 / 识别 / SMTP 发送器。"""
from __future__ import annotations

import pytest

from app.enums import UserRole
from app.models import User
from app.notify import NoBinding, build_smtp_sender


# ---------- 通知分发（真实 NotificationDispatcher） ----------

def test_notify_dispatch_real(session):
    from app.tasks.handlers import notify_dispatch
    u = User(username="alice", password_hash="x", role=UserRole.customer)
    session.add(u)
    session.commit()
    progress = []
    r = notify_dispatch(session, {"event_id": "evt1", "title": "订单发货", "content": "已发货",
                                  "recipients": [u.id]}, progress.append)
    assert r["dispatched"] == 1
    assert progress == [30, 90]


# ---------- 识别（真实 OCR/VLM 降级链） ----------

def test_recognize_real(monkeypatch):
    from app.tasks.handlers import recognize
    from app.vision import factory as vision_factory
    from app.vision.types import Recognition

    class FakeRecognizer:
        def recognize(self, data, file_type="image"):
            assert data == b"hello"
            return Recognition(engine="fake", text="识别结果", confidence=0.9)

    monkeypatch.setattr(vision_factory, "get_recognizer", lambda: FakeRecognizer())
    progress = []
    r = recognize(None, {"input": "hello"}, progress.append)
    assert r["text"] == "识别结果"
    assert r["engine"] == "fake"


# ---------- SMTP 发送器（配置驱动） ----------

def test_build_smtp_sender_no_config(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    sender = build_smtp_sender()
    assert sender(1, {"event_id": "e", "title": "t", "content": "c"}) is True  # no-op


def test_build_smtp_sender_real(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    sent = {}

    def fake_send(host, port, username, password, email, notification):
        sent.update(host=host, email=email)

    monkeypatch.setattr("app.notify._smtp_send", fake_send)
    sender = build_smtp_sender(lookup_email=lambda uid: "alice@example.com")
    assert sender(1, {"event_id": "e", "title": "t", "content": "c"}) is True
    assert sent == {"host": "smtp.example.com", "email": "alice@example.com"}


def test_build_smtp_sender_no_binding(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    sender = build_smtp_sender(lookup_email=lambda uid: None)
    with pytest.raises(NoBinding):
        sender(1, {"event_id": "e", "title": "t", "content": "c"})
