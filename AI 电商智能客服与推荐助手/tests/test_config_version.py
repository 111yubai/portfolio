"""Prompt / 配置版本管理测试：加载 / 热更新 / 回滚 / 非法拒绝。"""
from __future__ import annotations

import app.config_version as cv
from app.config_version import ConfigManager


# ---------- 加载：合法配置生效 ----------

def test_load_valid_config(session):
    cm = ConfigManager()
    r = cm.set(session, "threshold_refund", {"value": 7}, changed_by="admin")
    assert r["status"] == "ok"
    assert cm.get(session, "threshold_refund") == {"value": 7}


def test_version_increment(session):
    cm = ConfigManager()
    r1 = cm.set(session, "threshold_refund", {"value": 7})
    r2 = cm.set(session, "threshold_refund", {"value": 14})
    assert r1["version"] == "1.0.0"
    assert r2["version"] == "1.0.1"


# ---------- 热更新：改配置即时生效，不重启 ----------

def test_hot_reload(session):
    cm = ConfigManager()
    cm.set(session, "threshold_refund", {"value": 7}, changed_by="admin")
    assert cm.get(session, "threshold_refund") == {"value": 7}
    cm.set(session, "threshold_refund", {"value": 14}, changed_by="admin")
    assert cm.get(session, "threshold_refund") == {"value": 14}  # 即时生效


# ---------- 回滚：一键回滚到上一版本 ----------

def test_rollback(session):
    cm = ConfigManager()
    cm.set(session, "threshold_refund", {"value": 7}, changed_by="admin")
    cm.set(session, "threshold_refund", {"value": 14}, changed_by="admin")
    r = cm.rollback(session, "threshold_refund", changed_by="admin")
    assert r["status"] == "ok"
    assert cm.get(session, "threshold_refund") == {"value": 7}  # 恢复旧配置


def test_rollback_writes_audit(session):
    cm = ConfigManager()
    cm.set(session, "threshold_refund", {"value": 7})
    cm.set(session, "threshold_refund", {"value": 14})
    cm.rollback(session, "threshold_refund", changed_by="bob")
    hist = cm.history(session, "threshold_refund")
    assert "回滚到" in hist[0]["change_note"]  # 回滚写审计
    assert hist[0]["changed_by"] == "bob"


def test_rollback_to_nonexistent_version(session):
    cm = ConfigManager()
    cm.set(session, "threshold_refund", {"value": 7})
    r = cm.rollback_to(session, "threshold_refund", "9.9.9")
    assert "error" in r and "不存在" in r["error"]


# ---------- 非法配置：拒绝加载 + 告警 ----------

def test_invalid_rejected(session):
    cm = ConfigManager()
    cm.set(session, "persona_customer",
           {"name": "customer", "system_prompt": "你是客服", "tools": []}, changed_by="admin")
    r = cm.set(session, "persona_customer", {"name": "customer"}, changed_by="admin")  # 缺字段
    assert r["status"] == "rejected"
    assert "缺字段" in r["error"]
    assert cm.alerts  # 告警
    # 旧配置仍然生效（未被坏配置覆盖）
    assert cm.get(session, "persona_customer")["system_prompt"] == "你是客服"


def test_invalid_enum_rejected(session):
    cm = ConfigManager()
    # threshold 缺 value 字段
    r = cm.set(session, "threshold_refund", {"limit": 10})
    assert r["status"] == "rejected"
    assert "缺字段" in r["error"]


# ---------- prompt 存 prompts/ 目录 + 版本号 ----------

def test_prompt_file_versioned(session, tmp_path, monkeypatch):
    monkeypatch.setattr(cv, "PROMPTS_DIR", tmp_path)
    cm = cv.ConfigManager()
    r = cm.set(session, "prompt_recommend", "推荐商品的提示词", changed_by="admin")
    version = r["version"]
    path = tmp_path / f"prompt_recommend@{version}.txt"
    assert path.exists()  # 存 prompts/ 目录 + 版本号
    assert cv.ConfigManager.load_prompt_file("prompt_recommend", version) == "推荐商品的提示词"


# ---------- 变更记录：谁/何时/改了什么 ----------

def test_history_audit(session):
    cm = ConfigManager()
    cm.set(session, "threshold_refund", {"value": 7}, changed_by="alice", note="初始")
    cm.set(session, "threshold_refund", {"value": 14}, changed_by="bob", note="调高")
    hist = cm.history(session, "threshold_refund")
    assert len(hist) == 2
    assert hist[0]["changed_by"] == "bob" and hist[0]["change_note"] == "调高"
    assert hist[1]["changed_by"] == "alice" and hist[1]["change_note"] == "初始"
    assert all("created_at" in h for h in hist)
