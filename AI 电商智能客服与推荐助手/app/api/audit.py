"""安全/敏感操作审计写入（只追加，快照式）。"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from ..enums import SecurityAction
from ..models import SecurityEvent


def audit_security(
    session: Session,
    action: SecurityAction,
    resource: str,
    operator: Optional[dict] = None,
    resource_id: Optional[str] = None,
    detail: Optional[Any] = None,
) -> SecurityEvent:
    """写一条安全审计（不 commit，由调用方统一提交）。operator 为 current_user payload。"""
    ev = SecurityEvent(
        action=action,
        operator_id=operator.get("sub") if operator else None,
        operator_role=operator.get("role") if operator else None,
        resource=resource,
        resource_id=resource_id,
        detail=detail,
    )
    session.add(ev)
    return ev
