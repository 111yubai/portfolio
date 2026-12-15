"""API 端点清单加载 + 校验（供测试断言与模板 12 消费）。"""
from __future__ import annotations

import json
from pathlib import Path

_ENDPOINTS_PATH = Path(__file__).parent / "endpoints.json"

VALID_METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH"}
VALID_ROLES = {"anonymous", "customer", "agent", "admin"}
VALID_ERRORS = {401, 403, 404, 422, 429, 500}
VALID_TYPES = {"string", "int", "decimal", "float", "bool", "array", "object", "datetime"}


def load_endpoints() -> dict:
    with open(_ENDPOINTS_PATH, encoding="utf-8") as f:
        return json.load(f)


def _validate_fields(fields, where: str, errors: list) -> None:
    for f in fields:
        name = f.get("name", "?")
        if not f.get("name"):
            errors.append(f"{where} 字段缺 name")
        if f.get("type") not in VALID_TYPES:
            errors.append(f"{where}.{name} 缺合法 type")
        if "required" not in f:
            errors.append(f"{where}.{name} 缺 required")


def validate_endpoints() -> list:
    """返回错误列表；空列表 = 清单完整合规。"""
    data = load_endpoints()
    errors: list = []
    endpoints = data.get("endpoints", [])
    seen: set = set()

    # 顶层分页字段也需给全
    for key in ("pagination_query", "pagination_response"):
        fields = data.get(key)
        if isinstance(fields, list):
            _validate_fields(fields, key, errors)

    for i, ep in enumerate(endpoints):
        label = f"#{i} {ep.get('method', '?')} {ep.get('path', '?')}"
        for key in ("method", "path", "feature", "roles", "request", "response", "errors"):
            if key not in ep:
                errors.append(f"{label} 缺 {key}")
        if ep.get("method") not in VALID_METHODS:
            errors.append(f"{label} 非法 method {ep.get('method')}")

        ep_roles = ep.get("roles", [])
        if not ep_roles:
            errors.append(f"{label} roles 为空（需显式白名单）")
        for r in ep_roles:
            if r not in VALID_ROLES:
                errors.append(f"{label} 非法角色 {r}")

        for code in ep.get("errors", []):
            if code not in VALID_ERRORS:
                errors.append(f"{label} 非法错误码 {code}")
        # 受保护端点（非 anonymous）必须要求 token → 401
        if "anonymous" not in ep_roles and 401 not in ep.get("errors", []):
            errors.append(f"{label} 受保护端点缺 401")

        req = ep.get("request", {})
        for where in ("body", "query", "path"):
            fields = req.get(where)
            if isinstance(fields, list):
                _validate_fields(fields, f"{label}.request.{where}", errors)

        resp = ep.get("response", {})
        if isinstance(resp.get("body"), list):
            _validate_fields(resp["body"], f"{label}.response.body", errors)
        if resp.get("sse") and not resp.get("events"):
            errors.append(f"{label} SSE 端点缺 events 定义")

        key = (ep.get("method"), ep.get("path"))
        if key in seen:
            errors.append(f"{label} 重复端点 {key}")
        seen.add(key)

    # 错误码覆盖：模板 8 的 6 个状态码都要出现
    all_codes = set(data.get("global_errors", []))
    for ep in endpoints:
        all_codes |= set(ep.get("errors", []))
    for code in VALID_ERRORS:
        if code not in all_codes:
            errors.append(f"错误码 {code} 未覆盖（模板 8）")

    return errors


def contains_tbd(text: str) -> bool:
    for word in ("待定", "TBD", "TODO", "todo"):
        if word in text:
            return True
    return False
