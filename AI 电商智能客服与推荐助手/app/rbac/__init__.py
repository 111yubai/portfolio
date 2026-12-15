"""RBAC 权限策略：角色×资源×操作白名单 + 行级范围，默认 deny。"""
from .checker import (
    MATRIX,
    OPERATIONS,
    RESOURCES,
    ROLES,
    ROW_SCOPE,
    allowed_operations,
    can_access_row,
    check_permission,
    owner_column,
    row_scope,
)

__all__ = [
    "MATRIX",
    "OPERATIONS",
    "RESOURCES",
    "ROLES",
    "ROW_SCOPE",
    "allowed_operations",
    "can_access_row",
    "check_permission",
    "owner_column",
    "row_scope",
]
