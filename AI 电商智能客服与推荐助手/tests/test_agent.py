"""Agent 主循环测试：正常回合 / 单工具 / 多工具 / 死循环去重 / 审批 / 断线恢复。"""
from __future__ import annotations

from sqlalchemy import select

from app.agent import AgentLoop
from app.enums import UserRole
from app.models import AgentSession, User
from app.tools import register


def _register_tool(name, destructive=False):
    def fn(session, **kwargs):
        kwargs.pop("user", None)
        return {name: kwargs}
    fn.__name__ = name
    register(name, personas=[], call_limit=10, destructive=destructive)(fn)


_register_tool("agent_get_info", destructive=False)
_register_tool("agent_refund", destructive=True)


def _seed_users(session):
    alice = User(username="alice", password_hash="x", role=UserRole.customer)
    bob = User(username="bob", password_hash="x", role=UserRole.agent)
    session.add_all([alice, bob])
    session.commit()
    return alice.id, bob.id


# ---------- 正常回合：用户提问 → LLM 回复 ----------

def test_normal_turn(session):
    uid, _ = _seed_users(session)

    def llm(prompt):
        return "您好，有什么可以帮您？"

    loop = AgentLoop(llm)
    r = loop.run_turn(session, {"sub": uid, "role": "customer"}, "你好", "sess1")
    assert r["status"] == "done"
    assert r["reply"] == "您好，有什么可以帮您？"
    # 状态落库
    sess = session.execute(select(AgentSession).where(AgentSession.session_id == "sess1")).scalar_one()
    assert sess.context_json["state"] == "done"


# ---------- 单工具：过护栏 → 执行 → 回填 → 最终回复 ----------

def test_single_tool(session):
    uid, _ = _seed_users(session)
    responses = ['{"tool": "agent_get_info", "args": {"q": "库存"}}', "库存充足"]

    def llm(prompt):
        return responses.pop(0)

    loop = AgentLoop(llm)
    r = loop.run_turn(session, {"sub": uid, "role": "customer"}, "查库存", "sess1")
    assert r["status"] == "done"
    assert r["reply"] == "库存充足"
    assert r["tool_calls"] == 1


# ---------- 多工具：连续多次工具，循环到无工具不超限 ----------

def test_multi_tool(session):
    uid, _ = _seed_users(session)
    responses = [
        '{"tool": "agent_get_info", "args": {"q": "订单"}}',
        '{"tool": "agent_get_info", "args": {"q": "物流"}}',
        "处理完成",
    ]

    def llm(prompt):
        return responses.pop(0)

    loop = AgentLoop(llm)
    r = loop.run_turn(session, {"sub": uid, "role": "customer"}, "查订单和物流", "sess1")
    assert r["status"] == "done"
    assert r["tool_calls"] == 2


# ---------- 死循环：反复同工具 → 去重拦截 ----------

def test_dead_loop_dedup(session):
    uid, _ = _seed_users(session)

    def llm(prompt):
        return '{"tool": "agent_get_info", "args": {"q": "x"}}'  # 反复同一工具

    loop = AgentLoop(llm)
    r = loop.run_turn(session, {"sub": uid, "role": "customer"}, "问", "sess1")
    assert r["status"] == "error"
    assert "去重" in r["error"]


# ---------- 审批：退款工具挂起等审批，批准后继续 ----------

def test_approval_refund(session):
    uid, agent_id = _seed_users(session)
    responses = ['{"tool": "agent_refund", "args": {"order_id": 1}}', "退款已完成"]

    def llm(prompt):
        return responses.pop(0) if responses else "退款已完成"

    loop = AgentLoop(llm)
    r = loop.run_turn(session, {"sub": uid, "role": "customer"}, "我要退款", "sess1")
    assert r["status"] == "awaiting_approval"
    gate_id = r["gate_id"]
    assert loop.approval.pending_gate_id(session) == gate_id  # 门开着未执行

    # 批准 → 确定性重放 + 继续
    loop.approval.decide(session, {"gate_id": gate_id, "decision": "approve",
                                   "approver": {"sub": agent_id, "role": "agent"}})
    r2 = loop.resume(session, {"sub": uid, "role": "customer"}, "sess1")
    assert r2["status"] == "done"
    assert r2["reply"] == "退款已完成"


# ---------- 断线：中途断 → 落库可恢复，不自动重试 ----------

def test_disconnect_recover(session):
    uid, _ = _seed_users(session)

    def llm(prompt):
        return '{"tool": "agent_refund", "args": {"order_id": 1}}'

    loop1 = AgentLoop(llm)
    r = loop1.run_turn(session, {"sub": uid, "role": "customer"}, "退款", "sess1")
    assert r["status"] == "awaiting_approval"
    gate_id = r["gate_id"]

    # 断线：新 loop 实例（模拟重启）→ 从落库状态恢复
    loop2 = AgentLoop(llm)
    r2 = loop2.resume(session, {"sub": uid, "role": "customer"}, "sess1")
    assert r2["status"] == "awaiting_approval"
    assert r2["gate_id"] == gate_id  # 不自动重试，仍在等审批
