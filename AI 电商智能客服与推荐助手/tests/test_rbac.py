"""RBAC 权限矩阵测试：完整性 / 默认 deny / 行级收窄 / 与模板3资源对齐。"""
from __future__ import annotations

from app.rbac import (
    MATRIX,
    OPERATIONS,
    RESOURCES,
    ROLES,
    ROW_SCOPE,
    allowed_operations,
    can_access_row,
    check_permission,
)


# ---------- 对齐：角色/资源/操作清单与模板3 无遗漏 ----------

def test_roles_resources_operations_aligned():
    assert set(ROLES) == {"customer", "agent", "admin"}
    assert set(RESOURCES) == {"user", "product", "order", "cart", "review", "ticket"}
    assert set(OPERATIONS) == {"read", "write", "delete", "recommend", "refund", "reply", "escalate"}


def test_every_role_covers_all_resources():
    # 每个角色对 6 个资源都有显式白名单（空列表=deny），无遗漏、无待定
    for role in ROLES:
        assert set(MATRIX[role].keys()) == set(RESOURCES)


def test_matrix_references_only_valid_values():
    for role, perms in MATRIX.items():
        assert role in ROLES
        for resource, ops in perms.items():
            assert resource in RESOURCES
            for op in ops:
                assert op in OPERATIONS


# ---------- 完整性：关键白名单命中 ----------

def test_key_allowlist():
    assert check_permission("admin", "ticket", "refund") is True
    assert check_permission("admin", "user", "delete") is True
    assert check_permission("customer", "product", "recommend") is True
    assert check_permission("customer", "ticket", "refund") is True  # 发起退款
    assert check_permission("agent", "ticket", "reply") is True
    assert check_permission("agent", "ticket", "escalate") is True
    assert check_permission("agent", "ticket", "refund") is True  # 发起退款审批
    assert check_permission("agent", "order", "read") is True
    assert check_permission("customer", "cart", "delete") is True


def test_admin_is_full():
    for resource in RESOURCES:
        for op in ("read", "write", "delete"):
            assert check_permission("admin", resource, op) is True


# ---------- 默认 deny：未列出的组合 ----------

def test_default_deny():
    assert check_permission("customer", "order", "delete") is False
    assert check_permission("customer", "order", "write") is False
    assert check_permission("customer", "ticket", "escalate") is False
    assert check_permission("customer", "ticket", "reply") is False
    assert check_permission("customer", "review", "read") is False  # 评价经 product 内嵌读取
    assert check_permission("agent", "product", "recommend") is False
    assert check_permission("agent", "user", "read") is False
    assert check_permission("agent", "cart", "write") is False
    assert check_permission("agent", "order", "write") is False
    assert check_permission("agent", "product", "write") is False


def test_unknown_inputs_deny():
    assert check_permission("hacker", "order", "read") is False
    assert check_permission("customer", "order", "grant") is False
    assert check_permission("customer", "no_such_resource", "read") is False


# ---------- 行级收窄：越权返回 False（映射到 403） ----------

def test_row_scope_customer_own_only():
    # customer 查本人订单 → 允许
    assert can_access_row("customer", "order", 1, owner_id=1) is True
    # customer 查他人订单 → 拒绝（403）
    assert can_access_row("customer", "order", 1, owner_id=2) is False
    assert can_access_row("customer", "cart", 1, owner_id=1) is True
    assert can_access_row("customer", "cart", 1, owner_id=2) is False
    assert can_access_row("customer", "ticket", 1, owner_id=1) is True
    assert can_access_row("customer", "ticket", 1, owner_id=2) is False


def test_row_scope_agent_assigned_only():
    assert can_access_row("agent", "ticket", 5, assigned_agent_id=5) is True
    assert can_access_row("agent", "ticket", 5, assigned_agent_id=6) is False
    # agent 无 user/cart 访问权（none）
    assert can_access_row("agent", "user", 5, owner_id=5) is False
    assert can_access_row("agent", "cart", 5, owner_id=5) is False


def test_row_scope_admin_unrestricted():
    assert can_access_row("admin", "order", 1, owner_id=999) is True
    assert can_access_row("admin", "ticket", 1, assigned_agent_id=999) is True


def test_row_scope_product_public():
    assert can_access_row("customer", "product", 1, owner_id=None) is True


# ---------- row_scope 完整性 ----------

def test_row_scope_covers_all_roles_resources():
    for role in ROLES:
        assert set(ROW_SCOPE[role].keys()) == set(RESOURCES)


def test_allowed_operations_helper():
    assert allowed_operations("agent", "ticket") == ["read", "write", "reply", "escalate", "refund"]
    assert allowed_operations("agent", "user") == []
