"""RBAC 校验器：从 policy.json 加载策略，提供资源级权限检查 + 行级范围判断。

安全默认：未列出的 (角色, 资源, 操作) 组合一律 deny。
"""
from __future__ import annotations

import json
from pathlib import Path

_POLICY_PATH = Path(__file__).parent / "policy.json"

with open(_POLICY_PATH, encoding="utf-8") as _f:
    _policy = json.load(_f)

ROLES: list = _policy["roles"]
RESOURCES: list = _policy["resources"]
OPERATIONS: list = _policy["operations"]
MATRIX: dict = _policy["matrix"]
ROW_SCOPE: dict = _policy["row_scope"]

# 各资源「本人」行的属主列（row_scope=own 时用）
_OWNER_COLUMN = {
    "user": "id",
    "order": "user_id",
    "cart": "user_id",
    "review": "user_id",
    "ticket": "user_id",
}


def check_permission(role: str, resource: str, operation: str) -> bool:
    """资源级权限：白名单命中才允许，其余（含未知角色/资源/操作）一律 deny。"""
    if role not in ROLES or resource not in RESOURCES or operation not in OPERATIONS:
        return False
    return operation in MATRIX.get(role, {}).get(resource, [])


def allowed_operations(role: str, resource: str) -> list:
    """返回某角色在某资源上的允许操作列表（空列表 = 全禁）。"""
    return MATRIX.get(role, {}).get(resource, [])


def row_scope(role: str, resource: str) -> str:
    """返回行级范围：all / own / assigned / none。"""
    return ROW_SCOPE.get(role, {}).get(resource, "none")


def owner_column(resource: str) -> str | None:
    return _OWNER_COLUMN.get(resource)


def can_access_row(
    role: str,
    resource: str,
    current_user_id: int,
    *,
    owner_id: int | None = None,
    assigned_agent_id: int | None = None,
) -> bool:
    """行级范围判断：当前用户能否访问某一行数据。

    - all：任何行
    - own：owner_id == current_user_id
    - assigned：assigned_agent_id == current_user_id
    - none：不可访问
    """
    scope = row_scope(role, resource)
    if scope == "all":
        return True
    if scope == "own":
        return owner_id is not None and owner_id == current_user_id
    if scope == "assigned":
        return assigned_agent_id is not None and assigned_agent_id == current_user_id
    return False
