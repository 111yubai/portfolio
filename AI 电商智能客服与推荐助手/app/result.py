"""统一返回结构：所有 CRUD 一律返回 ``Result``，错误不裸抛。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


# 统一错误码（错误有明确文案，不裸抛异常）
ALREADY_EXISTS = "ALREADY_EXISTS"          # 唯一约束冲突
FOREIGN_KEY_VIOLATION = "FOREIGN_KEY_VIOLATION"  # 外键引用不存在
NOT_FOUND = "NOT_FOUND"                    # 记录不存在
VALIDATION_ERROR = "VALIDATION_ERROR"      # 空值 / 非法枚举 / CHECK 失败
INTERNAL_ERROR = "INTERNAL_ERROR"          # 其他未预期错误


@dataclass
class Result:
    ok: bool
    data: Any = None
    error_code: Optional[str] = None
    message: Optional[str] = None

    @classmethod
    def success(cls, data: Any = None) -> "Result":
        return cls(ok=True, data=data)

    @classmethod
    def failure(cls, error_code: str, message: str, data: Any = None) -> "Result":
        return cls(ok=False, data=data, error_code=error_code, message=message)
