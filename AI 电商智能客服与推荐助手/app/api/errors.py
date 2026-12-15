"""错误码语义 + ApiError + 异常统一兜底。"""
from __future__ import annotations

import logging
from enum import Enum

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)


class ErrorCode(str, Enum):
    UNAUTHORIZED = "UNAUTHORIZED"          # 401 缺/无效 token
    FORBIDDEN = "FORBIDDEN"                # 403 越权
    NOT_FOUND = "NOT_FOUND"                # 404 不存在
    VALIDATION_ERROR = "VALIDATION_ERROR"  # 422 校验失败
    RATE_LIMITED = "RATE_LIMITED"          # 429 限流
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    INTERNAL_ERROR = "INTERNAL_ERROR"      # 500 兜底


class ApiError(Exception):
    """业务异常：携带 HTTP 状态码 + 语义错误码 + 人类可读 detail。"""

    def __init__(self, status_code: int, error_code: str, detail: str):
        self.status_code = status_code
        self.error_code = error_code
        self.detail = detail
        super().__init__(detail)


_STATUS_TO_CODE = {
    401: ErrorCode.UNAUTHORIZED.value,
    403: ErrorCode.FORBIDDEN.value,
    404: ErrorCode.NOT_FOUND.value,
    405: ErrorCode.METHOD_NOT_ALLOWED.value,
    422: ErrorCode.VALIDATION_ERROR.value,
    429: ErrorCode.RATE_LIMITED.value,
}


def _field_path(loc: tuple) -> str:
    parts = [str(x) for x in loc if x not in ("body", "query", "path", "header")]
    return ".".join(parts) if parts else "body"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "error_code": exc.error_code},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = [{"field": _field_path(e.get("loc", ())), "message": e.get("msg", "")} for e in exc.errors()]
        return JSONResponse(
            status_code=422,
            content={"detail": errors, "error_code": ErrorCode.VALIDATION_ERROR.value},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": str(exc.detail),
                "error_code": _STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR.value),
            },
        )

    @app.exception_handler(Exception)
    async def _uncaught(request: Request, exc: Exception):
        # 统一 500 兜底：只记服务端日志，不向前端泄露堆栈/内部信息
        log.exception("未捕获异常：%s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "服务器内部错误", "error_code": ErrorCode.INTERNAL_ERROR.value},
        )
