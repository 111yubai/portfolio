"""临时提权（break-glass）：显式开启 + 时限 + 全程审计。

默认无跨域权限；提权是临时能力（非常驻角色），到期自动失效。
审计与授权同事务写入——审计写不进则整体回滚（审计缺失不静默放行）。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..enums import SecurityAction
from ..models import BreakGlassGrant, SecurityEvent
from ..result import VALIDATION_ERROR, Result


def open_breakglass(
    session: Session,
    user_id: int,
    reason: str,
    ttl: int = 300,
    granted_by: int | None = None,
) -> Result:
    """显式开启提权；reason 必填，否则拒绝开启。"""
    reason = (reason or "").strip()
    if not reason:
        return Result.failure(VALIDATION_ERROR, "提权必须记录原因")
    now = datetime.utcnow()
    grant = BreakGlassGrant(
        user_id=user_id, reason=reason, granted_by=granted_by or user_id,
        started_at=now, expires_at=now + timedelta(seconds=ttl),
    )
    session.add(grant)
    session.flush()
    # 审计：谁/何时/为何提权（与授权同事务，审计写不进则整体回滚）
    session.add(SecurityEvent(
        action=SecurityAction.break_glass_open, operator_id=user_id, resource="auth",
        resource_id=str(grant.id),
        detail={"reason": reason, "ttl": ttl, "expires_at": grant.expires_at.isoformat()},
    ))
    session.commit()
    session.refresh(grant)
    return Result.success({"grant_id": grant.id, "expires_at": grant.expires_at.isoformat(), "ttl": ttl})


def get_active_breakglass(session: Session, user_id: int, now: datetime | None = None) -> BreakGlassGrant | None:
    """返回当前有效授权；无 / 已过期 / 已撤销 → None。"""
    now = now or datetime.utcnow()
    return session.execute(
        select(BreakGlassGrant).where(
            BreakGlassGrant.user_id == user_id,
            BreakGlassGrant.revoked_at.is_(None),
            BreakGlassGrant.expires_at > now,
        ).order_by(BreakGlassGrant.id.desc())
    ).scalars().first()


def record_breakglass_use(session: Session, user: dict, resource: str, operation: str) -> None:
    """提权期间跨域操作审计（做了什么）。"""
    session.add(SecurityEvent(
        action=SecurityAction.break_glass_use, operator_id=user["sub"], operator_role=user["role"],
        resource=resource, resource_id=operation, detail={"break_glass": True},
    ))
    session.commit()


def revoke_breakglass(session: Session, user_id: int) -> Result:
    """手动撤销所有有效授权。"""
    now = datetime.utcnow()
    grants = session.execute(
        select(BreakGlassGrant).where(
            BreakGlassGrant.user_id == user_id,
            BreakGlassGrant.revoked_at.is_(None),
            BreakGlassGrant.expires_at > now,
        )
    ).scalars().all()
    for g in grants:
        g.revoked_at = now
    session.add(SecurityEvent(
        action=SecurityAction.break_glass_revoke, operator_id=user_id, resource="auth",
        detail={"revoked": len(grants)},
    ))
    session.commit()
    return Result.success({"revoked": len(grants)})
