"""CRUD 层：统一返回 ``Result``，错误不裸抛。

错误映射：
- 唯一约束冲突 → ALREADY_EXISTS（返回「已存在」而非崩溃）
- 外键引用不存在 → FOREIGN_KEY_VIOLATION
- 空值 / 非法枚举 → VALIDATION_ERROR（插入前拦截）
"""
from __future__ import annotations

import logging
from typing import Any, Optional, Type

from sqlalchemy import Enum as SAEnum, select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from .models import Base, Ticket
from .result import (
    ALREADY_EXISTS,
    FOREIGN_KEY_VIOLATION,
    INTERNAL_ERROR,
    NOT_FOUND,
    VALIDATION_ERROR,
    Result,
)

log = logging.getLogger(__name__)


def _enum_values(enum_type: SAEnum) -> set:
    ec = getattr(enum_type, "enum_class", None)
    if ec is not None:
        return {e.value for e in ec}
    return set(enum_type.enums or [])


def _validate(model: Type[Base], data: dict) -> list[str]:
    """校验必填字段（nullable=False 且无任何默认值）与枚举取值。"""
    errors: list[str] = []
    for col in model.__table__.columns:
        if col.primary_key and col.autoincrement:
            continue
        # 必填校验：非空、无 Python 默认、无 server 默认
        if (
            not col.nullable
            and col.default is None
            and col.server_default is None
            and (col.name not in data or data[col.name] is None)
        ):
            errors.append(f"{col.name}(必填)")
            continue
        # 枚举校验：值必须在枚举取值集合内
        if isinstance(col.type, SAEnum):
            val = data.get(col.name)
            if val is not None and val not in _enum_values(col.type):
                errors.append(f"{col.name}(非法枚举值 {val!r})")
    return errors


def _map_integrity_error(e: IntegrityError) -> tuple[str, str]:
    msg = str(e.orig) if getattr(e, "orig", None) else str(e)
    upper = msg.upper()
    if "UNIQUE" in upper:
        return ALREADY_EXISTS, f"记录已存在（唯一约束冲突）：{msg}"
    if "FOREIGN KEY" in upper:
        return FOREIGN_KEY_VIOLATION, f"外键引用不存在的记录：{msg}"
    if "NOT NULL" in upper or "CHECK" in upper:
        return VALIDATION_ERROR, f"字段校验失败：{msg}"
    return INTERNAL_ERROR, msg


def create(session: Session, model: Type[Base], **data: Any) -> Result:
    errors = _validate(model, data)
    if errors:
        return Result.failure(VALIDATION_ERROR, "；".join(errors))
    obj = model(**data)
    try:
        session.add(obj)
        session.flush()  # 触发约束但不提交，交由调用方管理事务
        return Result.success(obj)
    except IntegrityError as e:
        session.rollback()
        code, msg = _map_integrity_error(e)
        return Result.failure(code, msg)
    except (StatementError, LookupError, ValueError) as e:
        session.rollback()
        return Result.failure(VALIDATION_ERROR, f"字段值非法：{e}")
    except Exception as e:  # 兜底：不裸抛
        session.rollback()
        log.exception("create(%s) failed", model.__name__)
        return Result.failure(INTERNAL_ERROR, f"写入失败：{e}")


def get(session: Session, model: Type[Base], obj_id: int) -> Result:
    obj = session.get(model, obj_id)
    if obj is None:
        return Result.failure(NOT_FOUND, f"{model.__name__} id={obj_id} 不存在")
    return Result.success(obj)


def get_by(session: Session, model: Type[Base], **lookup: Any) -> Result:
    obj = session.execute(select(model).filter_by(**lookup)).scalars().first()
    if obj is None:
        return Result.failure(NOT_FOUND, f"{model.__name__} 未找到（{lookup}）")
    return Result.success(obj)


def update(session: Session, model: Type[Base], obj_id: int, **data: Any) -> Result:
    obj = session.get(model, obj_id)
    if obj is None:
        return Result.failure(NOT_FOUND, f"{model.__name__} id={obj_id} 不存在")
    enum_errs = [
        f"{col.name}(非法枚举值 {data[col.name]!r})"
        for col in model.__table__.columns
        if isinstance(col.type, SAEnum)
        and col.name in data
        and data[col.name] is not None
        and data[col.name] not in _enum_values(col.type)
    ]
    if enum_errs:
        return Result.failure(VALIDATION_ERROR, "；".join(enum_errs))
    for k, v in data.items():
        if hasattr(obj, k):
            setattr(obj, k, v)
    try:
        session.flush()
        return Result.success(obj)
    except IntegrityError as e:
        session.rollback()
        code, msg = _map_integrity_error(e)
        return Result.failure(code, msg)
    except Exception as e:
        session.rollback()
        log.exception("update(%s) failed", model.__name__)
        return Result.failure(INTERNAL_ERROR, f"更新失败：{e}")


def delete(session: Session, model: Type[Base], obj_id: int) -> Result:
    obj = session.get(model, obj_id)
    if obj is None:
        return Result.failure(NOT_FOUND, f"{model.__name__} id={obj_id} 不存在")
    try:
        session.delete(obj)
        session.flush()
        return Result.success({"deleted_id": obj_id})
    except IntegrityError as e:
        session.rollback()
        code, msg = _map_integrity_error(e)
        return Result.failure(code, f"删除被拒绝（外键/级联约束）：{msg}")
    except Exception as e:
        session.rollback()
        log.exception("delete(%s) failed", model.__name__)
        return Result.failure(INTERNAL_ERROR, f"删除失败：{e}")


def list_all(
    session: Session,
    model: Type[Base],
    limit: int = 100,
    offset: int = 0,
    **filters: Any,
) -> Result:
    stmt = select(model)
    for k, v in filters.items():
        stmt = stmt.where(getattr(model, k) == v)
    rows = session.execute(stmt.order_by(model.id).limit(limit).offset(offset)).scalars().all()
    return Result.success(rows)


def create_ticket_idempotent(session: Session, *, ticket_id: str, **fields: Any) -> Result:
    """幂等创建售后工单：同 ticket_id 已存在时直接返回已有工单，不新建。"""
    existing = session.execute(
        select(Ticket).where(Ticket.ticket_id == ticket_id)
    ).scalar_one_or_none()
    if existing is not None:
        return Result.success(existing)
    return create(session, Ticket, ticket_id=ticket_id, **fields)
