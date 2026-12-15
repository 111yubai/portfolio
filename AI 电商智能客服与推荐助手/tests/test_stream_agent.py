"""流式 Agent + /v1/chat 端点测试：适配器 / 回复 / 工具 / 审批门 / 会话落库 / 审批 resume / 端点。"""
from __future__ import annotations

import asyncio
import json

from sqlalchemy import select

from app.enums import UserRole
from app.llm.streaming import mock_stream_fn, stream_chat_completion
from app.models import AgentMessage, AgentSession, User
from app.stream_agent import StreamingAgent
from app.tools import register


def _collect(agen) -> list:
    async def _c():
        return [x async for x in agen]
    return asyncio.run(_c())


def _unified(events):
    async def gen():
        for e in events:
            yield e
    return gen()


def _register_tool(name, destructive=False):
    def fn(session, **kwargs):
        kwargs.pop("user", None)
        return {name: kwargs}
    fn.__name__ = name
    register(name, personas=[], call_limit=10, destructive=destructive)(fn)


_register_tool("stream_get_info", destructive=False)
_register_tool("stream_refund", destructive=True)


def _seed_users(session):
    alice = User(username="alice", password_hash="x", role=UserRole.customer)
    bob = User(username="bob", password_hash="x", role=UserRole.agent)
    session.add_all([alice, bob])
    session.commit()
    return alice.id, bob.id


# ---------- 流式适配器 ----------

def test_stream_chat_completion_delta():
    events = _collect(stream_chat_completion(mock_stream_fn(text="你好")))
    assert events[0] == {"type": "delta", "content": "你"}
    assert events[1] == {"type": "delta", "content": "好"}
    assert events[2]["type"] == "done"
    assert events[2]["finish_reason"] == "stop"


def test_stream_chat_completion_tool_call():
    events = _collect(stream_chat_completion(
        mock_stream_fn(tool_call={"name": "query_order", "arguments": {"order_id": "x"}})))
    assert events[0]["type"] == "tool_call"
    assert events[0]["name"] == "query_order"
    assert events[0]["arguments"] == {"order_id": "x"}  # arguments 分片已拼接
    assert events[1]["type"] == "done"
    assert events[1]["finish_reason"] == "tool_calls"


# ---------- StreamingAgent ----------

def test_streaming_agent_reply(session):
    uid, _ = _seed_users(session)

    def llm_stream_factory(messages, tools=None):
        return _unified([
            {"type": "delta", "content": "你好"},
            {"type": "delta", "content": "，有"},
            {"type": "done", "finish_reason": "stop", "usage": {"total_tokens": 3}},
        ])

    agent = StreamingAgent(llm_stream_factory)
    frames = _collect(agent.stream_turn(session, {"sub": uid, "role": "customer"}, "问", "sess1"))
    assert any(f.startswith("event: message") for f in frames)
    assert "你好" in frames[0] and "，有" in frames[1]
    assert frames[-1].startswith("event: done")
    assert "total_tokens" in frames[-1]


def test_streaming_agent_tool_backfill(session):
    uid, _ = _seed_users(session)
    state = {"n": 0}

    def llm_stream_factory(messages, tools=None):
        state["n"] += 1
        if state["n"] == 1:
            return _unified([{"type": "tool_call", "name": "stream_get_info", "arguments": {"q": "库存"}}])
        return _unified([
            {"type": "delta", "content": "库存充足"},
            {"type": "done", "finish_reason": "stop", "usage": {}},
        ])

    agent = StreamingAgent(llm_stream_factory)
    frames = _collect(agent.stream_turn(session, {"sub": uid, "role": "customer"}, "查库存", "sess1"))
    # tool_call 帧（通知前端）+ 最终回复
    assert any("event: tool_call" in f for f in frames)
    assert any("stream_get_info" in f for f in frames)
    assert any("库存充足" in f for f in frames)
    assert frames[-1].startswith("event: done")


def test_streaming_agent_approval(session):
    uid, _ = _seed_users(session)

    def llm_stream_factory(messages, tools=None):
        return _unified([{"type": "tool_call", "name": "stream_refund", "arguments": {"order_id": 1}}])

    agent = StreamingAgent(llm_stream_factory)
    frames = _collect(agent.stream_turn(session, {"sub": uid, "role": "customer"}, "退款", "sess1"))
    # tool_call 帧 + done 帧（awaiting_approval + gate_id）
    assert any("event: tool_call" in f for f in frames)
    assert any("awaiting_approval" in f for f in frames)
    assert any("gate_" in f for f in frames)
    assert frames[-1].startswith("event: done")


# ---------- 会话落库 ----------

def test_streaming_agent_persists_session(session):
    uid, _ = _seed_users(session)

    def llm_stream_factory(messages, tools=None):
        return _unified([
            {"type": "delta", "content": "回复"},
            {"type": "done", "finish_reason": "stop", "usage": {}},
        ])

    agent = StreamingAgent(llm_stream_factory)
    _collect(agent.stream_turn(session, {"sub": uid, "role": "customer"}, "你好", "persist1"))

    sess = session.execute(select(AgentSession).where(AgentSession.session_id == "persist1")).scalar_one()
    msgs = session.execute(select(AgentMessage).where(AgentMessage.session_id == sess.id)
                           .order_by(AgentMessage.seq)).scalars().all()
    assert [m.role.value for m in msgs] == ["user", "assistant"]
    assert msgs[0].content == "你好"
    assert msgs[1].content == "回复"
    assert sess.context_json["state"] == "done"
    assert sess.message_count == 2


def test_streaming_agent_persists_tool_message(session):
    uid, _ = _seed_users(session)
    state = {"n": 0}

    def llm_stream_factory(messages, tools=None):
        state["n"] += 1
        if state["n"] == 1:
            return _unified([{"type": "tool_call", "name": "stream_get_info", "arguments": {"q": "库存"}}])
        return _unified([{"type": "delta", "content": "库存充足"}, {"type": "done", "finish_reason": "stop", "usage": {}}])

    agent = StreamingAgent(llm_stream_factory)
    _collect(agent.stream_turn(session, {"sub": uid, "role": "customer"}, "查库存", "persist2"))

    sess = session.execute(select(AgentSession).where(AgentSession.session_id == "persist2")).scalar_one()
    msgs = session.execute(select(AgentMessage).where(AgentMessage.session_id == sess.id)
                           .order_by(AgentMessage.seq)).scalars().all()
    assert [m.role.value for m in msgs] == ["user", "tool", "assistant"]
    assert msgs[1].tool_name == "stream_get_info"  # 工具消息落库（含 tool_name）


# ---------- 审批 resume ----------

def test_streaming_agent_resume_after_approval(session):
    uid, agent_id = _seed_users(session)
    state = {"n": 0}

    def llm_stream_factory(messages, tools=None):
        state["n"] += 1
        if state["n"] == 1:
            return _unified([{"type": "tool_call", "name": "stream_refund", "arguments": {"order_id": 1}}])
        return _unified([{"type": "delta", "content": "已退款"}, {"type": "done", "finish_reason": "stop", "usage": {}}])

    agent = StreamingAgent(llm_stream_factory)
    frames = _collect(agent.stream_turn(session, {"sub": uid, "role": "customer"}, "退款", "resume1"))
    assert any("awaiting_approval" in f for f in frames)

    # 挂起状态落库（gate_id 持久化在 context_json）
    sess = session.execute(select(AgentSession).where(AgentSession.session_id == "resume1")).scalar_one()
    assert sess.context_json["state"] == "awaiting_approval"
    gate_id = sess.context_json["gate_id"]
    assert gate_id

    # 仍未批准时 resume → 不自动重试，仍 awaiting_approval
    frames_still = _collect(agent.resume_stream(session, {"sub": uid, "role": "customer"}, "resume1"))
    assert any("awaiting_approval" in f for f in frames_still)
    assert not any("已退款" in f for f in frames_still)

    # 客服批准后 resume → 确定性重放 + 继续流式
    agent.approval.decide(session, {"gate_id": gate_id, "decision": "approve",
                                    "approver": {"sub": agent_id, "role": "agent"}})
    frames2 = _collect(agent.resume_stream(session, {"sub": uid, "role": "customer"}, "resume1"))
    assert any("已退款" in f for f in frames2)
    assert frames2[-1].startswith("event: done")

    # 重放结果 + 最终回复落库
    msgs = session.execute(select(AgentMessage).where(AgentMessage.session_id == sess.id)
                           .order_by(AgentMessage.seq)).scalars().all()
    assert [m.role.value for m in msgs] == ["user", "tool", "assistant"]
    assert msgs[1].tool_name == "stream_refund"  # 重放的工具结果落库
    assert msgs[2].content == "已退款"
    assert sess.context_json["state"] == "done"


def test_streaming_agent_resume_unknown_session(session):
    agent = StreamingAgent(lambda messages, tools=None: _unified([{"type": "done", "finish_reason": "stop"}]))
    frames = _collect(agent.resume_stream(session, {"sub": 1, "role": "customer"}, "nope"))
    assert any("SESSION_NOT_FOUND" in f for f in frames)


# ---------- /v1/chat 端点 ----------

def test_v1_chat_endpoint(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    from app.api.main import create_app
    from app.api.security import hash_password
    from app.db import get_db
    from app.models import Base

    db_path = tmp_path / "stream.db"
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

    # 种子用户
    s = factory()
    u = User(username="alice", password_hash=hash_password("secret"), role=UserRole.customer)
    s.add(u)
    s.commit()
    s.close()

    # mock 流式 Agent
    def _mock_agent(persona=None):
        def llm_stream_factory(messages, tools=None):
            return _unified([
                {"type": "delta", "content": "你好"},
                {"type": "done", "finish_reason": "stop", "usage": {"total_tokens": 2}},
            ])
        return StreamingAgent(llm_stream_factory)

    monkeypatch.setattr("app.api.main.build_streaming_agent", _mock_agent)

    client = TestClient(app, raise_server_exceptions=False)
    r = client.post("/auth/login", json={"username": "alice", "password": "secret"})
    token = r.json()["data"]["access_token"]

    resp = client.post("/v1/chat", json={"message": "你好"},
                       headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert "event: message" in resp.text
    assert "event: done" in resp.text


def test_v1_chat_resume_endpoint(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    from app.api.main import create_app
    from app.api.security import hash_password
    from app.db import get_db
    from app.models import Base

    db_path = tmp_path / "resume.db"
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

    # 种子：alice 客户 + bob 客服
    s = factory()
    s.add_all([
        User(username="alice", password_hash=hash_password("secret"), role=UserRole.customer),
        User(username="bob", password_hash=hash_password("secret"), role=UserRole.agent),
    ])
    s.commit()
    s.close()

    # 无状态 mock：根据 messages 里是否已有 tool 结果决定走工具还是回复（模拟真实 LLM 的延续）
    def _mock_agent(persona=None):
        def llm_stream_factory(messages, tools=None):
            has_tool_result = any(isinstance(m, dict) and m.get("role") == "tool" for m in messages)
            if has_tool_result:
                return _unified([{"type": "delta", "content": "已退款"},
                                 {"type": "done", "finish_reason": "stop", "usage": {}}])
            return _unified([{"type": "tool_call", "id": "call_1", "name": "stream_refund",
                              "arguments": {"order_id": 1}}])
        return StreamingAgent(llm_stream_factory)

    monkeypatch.setattr("app.api.main.build_streaming_agent", _mock_agent)

    client = TestClient(app, raise_server_exceptions=False)
    alice = client.post("/auth/login", json={"username": "alice", "password": "secret"}).json()["data"]["access_token"]
    bob = client.post("/auth/login", json={"username": "bob", "password": "secret"}).json()["data"]["access_token"]

    # 1) 对话 → 破坏性工具 → awaiting_approval + gate_id
    r1 = client.post("/v1/chat", json={"message": "退款", "session_id": "resume_ep"},
                     headers={"Authorization": f"Bearer {alice}"})
    assert "awaiting_approval" in r1.text
    gate_id = None
    for line in r1.text.split("\n"):
        if line.startswith("data:"):
            d = json.loads(line[5:].strip())
            if "gate_id" in d:
                gate_id = d["gate_id"]
    assert gate_id

    # 2) 客服批准
    r2 = client.post("/v1/chat/approve", json={"gate_id": gate_id, "decision": "approve"},
                     headers={"Authorization": f"Bearer {bob}"})
    assert r2.status_code == 200
    assert r2.json()["data"]["status"] == "approved"

    # 3) 续跑 → 重放 + 继续流式
    r3 = client.post("/v1/chat/resume", json={"session_id": "resume_ep"},
                     headers={"Authorization": f"Bearer {alice}"})
    assert r3.status_code == 200
    assert "已退款" in r3.text
    assert "event: done" in r3.text
