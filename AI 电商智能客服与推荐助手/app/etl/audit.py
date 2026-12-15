"""导入/导出审计日志写入。"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from ..enums import TransferAction, TransferStatus
from ..models import AuditLog


def log(
    session: Session,
    action: TransferAction,
    entity: str,
    status: TransferStatus,
    operator: Optional[str] = None,
    detail: Optional[Any] = None,
) -> AuditLog:
    """写一条审计日志（只追加，不 commit，由调用方统一提交）。"""
    entry = AuditLog(action=action, entity=entity, status=status, operator=operator, detail=detail)
    session.add(entry)
    return entry
