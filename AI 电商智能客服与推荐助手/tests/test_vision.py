"""多模态识别测试：上传校验 / 降级链 / 低置信人工复核 / 异步轮询。"""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.main import create_app
from app.api.security import hash_password
from app.db import get_db
from app.enums import UserRole
from app.models import Base, User
from app.vision import (
    OversizeError,
    RecognitionError,
    Recognizer,
    UnsupportedFormatError,
    validate_and_route,
)
from app.vision import factory as vision_factory
from app.vision import storage as vision_storage


class FakeEngine:
    """可编程引擎：result 为返回 dict，error 为要抛的异常实例。"""
    def __init__(self, name, result=None, error=None):
        self.name = name
        self.result = result
        self.error = error
        self.calls = 0

    def recognize(self, data):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


# ---------- 校验与路由 ----------

def test_validate_and_route():
    assert validate_and_route("a.png", b"x") == "image"
    assert validate_and_route("a.PDF", b"%PDF-x") == "pdf"
    with pytest.raises(UnsupportedFormatError):
        validate_and_route("a.txt", b"hello")
    with pytest.raises(UnsupportedFormatError):
        validate_and_route("a.png", b"")
    with pytest.raises(OversizeError):
        validate_and_route("a.png", b"x" * 100, max_size=10)


# ---------- 识别降级链（OCR → VLM → 报错） ----------

def test_recognizer_ocr_success():
    ocr = FakeEngine("fake_ocr", {"text": "蓝牙耳机", "confidence": 0.95, "fields": {"name": "蓝牙耳机"}})
    r = Recognizer(ocr, FakeEngine("fake_vlm")).recognize(b"img")
    assert r.engine == "fake_ocr"
    assert r.confidence == 0.95
    assert r.needs_review is False and r.degraded is False


def test_recognizer_ocr_fail_vlm_fallback():
    ocr = FakeEngine("fake_ocr", error=RuntimeError("ocr down"))
    vlm = FakeEngine("fake_vlm", {"text": "蓝牙耳机", "confidence": 0.9, "fields": {}})
    r = Recognizer(ocr, vlm).recognize(b"img")
    assert r.engine == "fake_vlm"
    assert r.degraded is True
    assert r.needs_review is False


def test_recognizer_low_confidence_vlm_needs_review():
    ocr = FakeEngine("fake_ocr", {"text": "?", "confidence": 0.4, "fields": {}})
    vlm = FakeEngine("fake_vlm", {"text": "?", "confidence": 0.5, "fields": {}})
    r = Recognizer(ocr, vlm).recognize(b"img")
    assert r.engine == "fake_vlm"
    assert r.degraded is True and r.needs_review is True


def test_recognizer_ocr_low_vlm_fail_needs_review():
    ocr = FakeEngine("fake_ocr", {"text": "?", "confidence": 0.5, "fields": {}})
    vlm = FakeEngine("fake_vlm", error=RuntimeError("vlm down"))
    r = Recognizer(ocr, vlm).recognize(b"img")
    assert r.engine == "fake_ocr"
    assert r.needs_review is True
    assert "VLM" in r.error  # 不静默：记录降级失败原因


def test_recognizer_both_fail_raises():
    ocr = FakeEngine("fake_ocr", error=RuntimeError("ocr down"))
    vlm = FakeEngine("fake_vlm", error=RuntimeError("vlm down"))
    with pytest.raises(RecognitionError):
        Recognizer(ocr, vlm).recognize(b"img")


def test_recognizer_pdf_route():
    doc = FakeEngine("fake_doc", {"text": "规格表", "confidence": 0.9, "fields": {}})
    r = Recognizer(FakeEngine("fake_ocr"), FakeEngine("fake_vlm"), doc).recognize(b"%PDF", "pdf")
    assert r.engine == "fake_doc"


# ---------- API：上传 / 轮询 / 人工复核 ----------

@pytest.fixture
def api(tmp_path, monkeypatch):
    db_path = tmp_path / "vision.db"
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False}, future=True)

    @event.listens_for(eng, "connect")
    def _fk(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(eng)
    factory = sessionmaker(bind=eng, expire_on_commit=False)

    app = create_app()

    def override_get_db():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(vision_storage, "UPLOAD_DIR", str(tmp_path / "uploads"))

    client = TestClient(app, raise_server_exceptions=False)
    yield client, factory
    client.close()
    eng.dispose()


def _seed_user(factory, username="alice", role=UserRole.customer):
    s = factory()
    u = User(username=username, password_hash=hash_password("secret"), role=role)
    s.add(u)
    s.commit()
    uid = u.id
    s.close()
    return uid


def _login(client, username="alice"):
    r = client.post("/auth/login", json={"username": username, "password": "secret"})
    assert r.status_code == 200
    return r.json()["data"]["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _wait(client, token, task_id, target, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/tasks/{task_id}", headers=_h(token))
        data = r.json()["data"]
        if data["status"] == target:
            return data
        time.sleep(0.05)
    return None


def _set_recognizer(monkeypatch, ocr, vlm, doc=None, threshold=0.85):
    rec = Recognizer(ocr, vlm, doc, threshold=threshold)
    monkeypatch.setattr(vision_factory, "get_recognizer", lambda: rec)
    return rec


def test_upload_valid_image_returns_task_id(api, monkeypatch):
    client, factory = api
    _seed_user(factory)
    token = _login(client)
    ocr = FakeEngine("fake_ocr", {"text": "蓝牙耳机", "confidence": 0.95, "fields": {"name": "蓝牙耳机"}})
    _set_recognizer(monkeypatch, ocr, FakeEngine("fake_vlm"))

    r = client.post("/vision/upload", files={"file": ("a.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
                    headers=_h(token))
    assert r.status_code == 200
    task_id = r.json()["data"]["task_id"]
    assert task_id

    data = _wait(client, token, task_id, "done")
    assert data is not None
    assert data["result"]["engine"] == "fake_ocr"
    assert data["result"]["confidence"] == 0.95
    assert data["result"]["fields"]["name"] == "蓝牙耳机"


def test_upload_invalid_format_rejected(api):
    client, factory = api
    _seed_user(factory)
    token = _login(client)
    r = client.post("/vision/upload", files={"file": ("a.txt", b"hello", "text/plain")}, headers=_h(token))
    assert r.status_code == 422
    assert r.json()["error_code"] == "VALIDATION_ERROR"


def test_upload_oversized_rejected(api, monkeypatch):
    client, factory = api
    _seed_user(factory)
    token = _login(client)
    monkeypatch.setattr("app.api.main.MAX_UPLOAD_SIZE", 10)
    r = client.post("/vision/upload", files={"file": ("a.png", b"x" * 100, "image/png")}, headers=_h(token))
    assert r.status_code == 422


def test_low_confidence_needs_review_then_corrected(api, monkeypatch):
    client, factory = api
    _seed_user(factory, "alice", UserRole.customer)
    _seed_user(factory, "agent1", UserRole.agent)
    customer = _login(client, "alice")

    # 低置信 OCR + VLM 失败 → needs_review
    ocr = FakeEngine("fake_ocr", {"text": "?", "confidence": 0.5, "fields": {}})
    vlm = FakeEngine("fake_vlm", error=RuntimeError("vlm down"))
    _set_recognizer(monkeypatch, ocr, vlm)

    r = client.post("/vision/upload", files={"file": ("a.png", b"img", "image/png")}, headers=_h(customer))
    task_id = r.json()["data"]["task_id"]
    data = _wait(client, customer, task_id, "done")
    assert data is not None
    assert data["result"]["needs_review"] is True  # 低置信 → 标人工复核

    # 客服人工复核修正
    agent = _login(client, "agent1")
    r2 = client.post(f"/vision/tasks/{task_id}/review", json={"corrections": {"name": "蓝牙耳机"}},
                     headers=_h(agent))
    assert r2.status_code == 200
    body = r2.json()["data"]
    assert body["review_status"] == "reviewed"
    assert body["fields"]["name"] == "蓝牙耳机"

    # 复核后 needs_review 撤销
    s = factory()
    from app.models import TaskRecord
    from sqlalchemy import select
    rec = s.execute(select(TaskRecord).where(TaskRecord.task_id == task_id)).scalar_one()
    s.close()
    assert rec.result["needs_review"] is False
    assert rec.result["review_status"] == "reviewed"
