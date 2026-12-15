"""迁移测试：建表 / 降级 / up-down 可反复执行。"""
from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

ROOT = Path(__file__).resolve().parent.parent

EXPECTED_TABLES = {
    "users", "categories", "products", "orders", "order_items",
    "cart_items", "reviews", "tickets", "agent_sessions", "agent_messages",
    "agent_memories", "approval_gates", "llm_interactions", "knowledge_sources",
    "graph_nodes", "graph_edges", "audit_logs", "security_events",
    "task_records", "scheduler_runs", "break_glass_grants",
    "plan_runs", "config_versions", "notifications", "warning_logs", "integration_events",
}


@pytest.fixture
def mig_url(tmp_path):
    return f"sqlite:///{tmp_path / 'mig.db'}"


@pytest.fixture
def cfg(mig_url):
    c = Config(str(ROOT / "alembic.ini"))
    c.attributes["sqlalchemy.url"] = mig_url
    return c


def _table_names(mig_url):
    eng = create_engine(mig_url)
    try:
        return set(inspect(eng).get_table_names())
    finally:
        eng.dispose()


def test_upgrade_creates_all_tables(cfg, mig_url):
    command.upgrade(cfg, "head")
    assert EXPECTED_TABLES <= _table_names(mig_url)


def test_downgrade_drops_all_tables(cfg, mig_url):
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    assert not (EXPECTED_TABLES & _table_names(mig_url))


def test_upgrade_downgrade_repeatable(cfg, mig_url):
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    assert EXPECTED_TABLES <= _table_names(mig_url)
