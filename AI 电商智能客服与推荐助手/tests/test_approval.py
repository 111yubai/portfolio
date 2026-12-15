"""人工审批/确认门测试：拦截 / 批准重放 / 门绑定 / 绕过 / 幂等 / fail-closed。"""
from __future__ import annotations

from app.approval import ApprovalManager
from app.enums import UserRole
from app.models import User
from app.tools import register

EXECUTED = []


def _mock(name, destructive):
    def fn(session, **kwargs):
        kwargs.pop("user", None)  # 只记录工具参数
        EXECUTED.append((name, dict(kwargs)))
        return {name: True}
    fn.__name__ = name
    register(name, personas=[], call_limit=10, destructive=destructive)(fn)


_mock("refund", True)
_mock("cancel_order", True)
_mock("read", False)


def _seed_users(session):
    alice = User(username="alice", password_hash="x", role=UserRole.customer)
    bob = User(username="bob", password_hash="x", role=UserRole.agent)
    session.add_all([alice, bob])
    session.commit()
    return alice.id, bob.id


def _approve(gate_id, agent_id):
    return {"gate_id": gate_id, "decision": "approve", "approver": {"sub": agent_id, "role": "agent"}}


# ---------- 审批拦截：需审批工具 → 登记待批，不执行 ----------

def test_approval_intercept(session):
    uid, _ = _seed_users(session)
    EXECUTED.clear()
    am = ApprovalManager()
    r = am.execute_guarded(session, "refund", {"order_id": 1}, {"sub": uid, "role": "customer"})
    assert r["status"] == "pending_approval"
    assert EXECUTED == []                        # 未执行
    assert am.pending_gate_id(session) == r["gate_id"]  # 登记待批


# ---------- 批准 → 确定性重放执行 ----------

def test_approve_replay(session):
    uid, agent_id = _seed_users(session)
    EXECUTED.clear()
    am = ApprovalManager()
    gate_id = am.open_gate(session, "refund", "refund", {"order_id": 1}, uid)
    r = am.decide(session, _approve(gate_id, agent_id))
    assert r["status"] == "approved"
    assert am.replay(session, gate_id) == {"refund": True}
    assert EXECUTED == [("refund", {"order_id": 1})]  # 重放执行


# ---------- 门绑定：批准门 A 只执行 A，不执行 B ----------

def test_gate_binding(session):
    uid, agent_id = _seed_users(session)
    EXECUTED.clear()
    am = ApprovalManager()
    gate_a = am.open_gate(session, "refund", "refund", {"order_id": 1}, uid)
    gate_b = am.open_gate(session, "cancel_order", "cancel_order", {"order_id": 2}, uid)
    am.decide(session, _approve(gate_a, agent_id))
    assert am.replay(session, gate_a) == {"refund": True}
    assert EXECUTED == [("refund", {"order_id": 1})]  # 只执行 A
    assert "error" in am.replay(session, gate_b)      # B 未批准 → 拒绝
    assert EXECUTED == [("refund", {"order_id": 1})]  # B 未执行


# ---------- 绕过：门开着调其他工具 → 拦截 ----------

def test_gate_open_blocks_other_tools(session):
    uid, _ = _seed_users(session)
    EXECUTED.clear()
    am = ApprovalManager()
    am.execute_guarded(session, "refund", {"order_id": 1}, {"sub": uid, "role": "customer"})
    r = am.execute_guarded(session, "read", {}, {"sub": uid, "role": "customer"})
    assert "error" in r and "拦截" in r["error"]
    assert EXECUTED == []  # read 未执行


# ---------- 重复批准 / 重放 → 幂等 ----------

def test_duplicate_approve_idempotent(session):
    uid, agent_id = _seed_users(session)
    EXECUTED.clear()
    am = ApprovalManager()
    gate_id = am.open_gate(session, "refund", "refund", {"order_id": 1}, uid)
    am.decide(session, _approve(gate_id, agent_id))
    # 双击重复批准 → 幂等（不报错、不重复）
    r2 = am.decide(session, _approve(gate_id, agent_id))
    assert r2["status"] == "approved"
    am.replay(session, gate_id)
    am.replay(session, gate_id)
    assert len(EXECUTED) == 1  # 只执行一次


# ---------- 决定与门不匹配 / 非法决定 / 缺身份越权 ----------

def test_decision_gate_mismatch(session):
    _, agent_id = _seed_users(session)
    am = ApprovalManager()
    r = am.decide(session, _approve("gate_nonexistent", agent_id))
    assert "error" in r and "不存在" in r["error"]


def test_natural_language_rejected(session):
    uid, agent_id = _seed_users(session)
    am = ApprovalManager()
    gate_id = am.open_gate(session, "refund", "refund", {}, uid)
    r = am.decide(session, {"gate_id": gate_id, "decision": "批准",
                            "approver": {"sub": agent_id, "role": "agent"}})
    assert "error" in r and "非法决定" in r["error"]
    assert am.pending_gate_id(session) == gate_id  # 门仍是 pending


def test_missing_identity_fail_closed(session):
    uid, agent_id = _seed_users(session)
    am = ApprovalManager()
    gate_id = am.open_gate(session, "refund", "refund", {}, uid)
    # 缺身份
    r = am.decide(session, {"gate_id": gate_id, "decision": "approve"})
    assert "error" in r and "fail-closed" in r["error"]
    # 越权（customer 不能审批）
    r2 = am.decide(session, {"gate_id": gate_id, "decision": "approve",
                             "approver": {"sub": uid, "role": "customer"}})
    assert "error" in r2 and "无权" in r2["error"]


# ---------- 重启可恢复：从实体重建 ----------

def test_restart_recoverable(session):
    uid, _ = _seed_users(session)
    am = ApprovalManager()
    gate_id = am.open_gate(session, "refund", "refund", {}, uid)
    am2 = ApprovalManager()  # 模拟重启：新管理器，无内存态
    assert am2.pending_gate_id(session) == gate_id  # 从 DB 实体重建
