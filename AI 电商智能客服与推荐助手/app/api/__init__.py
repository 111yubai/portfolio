"""REST API 层：统一响应格式 + 错误码语义 + 异常兜底 + 分页 + 认证/限流。"""
from .main import app, create_app

__all__ = ["app", "create_app"]
