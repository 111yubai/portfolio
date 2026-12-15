"""商品 CSV 导入：解析 → 校验 → 按 sku 合并落库（幂等），逐行报错不整批失败。"""
from __future__ import annotations

import csv
import io
import json
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..enums import ProductStatus, TransferAction, TransferStatus
from ..models import Category, Product
from ..result import INTERNAL_ERROR, VALIDATION_ERROR, Result
from .audit import log


class RowError(Exception):
    """单行校验错误，触发 savepoint 回滚并记录到逐行报错。"""


def _parse_csv(csv_text: str) -> List[dict]:
    text = (csv_text or "").strip()
    if not text:
        return []
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return []
    return [row for row in reader]


def _parse_tags(raw: Optional[str]) -> List[str]:
    if raw is None or raw.strip() == "":
        return []
    raw = raw.strip()
    if raw.startswith("["):
        try:
            val = json.loads(raw)
            return val if isinstance(val, list) else []
        except json.JSONDecodeError:
            return []
    return [t.strip() for t in raw.split(",") if t.strip()]


def _import_row(session: Session, row: dict) -> dict:
    """校验并合并单行；校验失败抛 RowError，成功返回 {"created": bool, "sku": str}。"""
    sku = (row.get("sku") or "").strip()
    name = (row.get("name") or "").strip()
    price_raw = (row.get("price") or "").strip()
    category_raw = (row.get("category_id") or "").strip()

    if not sku:
        raise RowError("缺字段 sku")
    if not name:
        raise RowError("缺字段 name")
    if not price_raw:
        raise RowError("缺字段 price")
    if not category_raw:
        raise RowError("缺字段 category_id")

    try:
        price = Decimal(price_raw)
        if price <= 0:
            raise RowError(f"price 必须 > 0：{price_raw}")
    except (InvalidOperation, ValueError):
        raise RowError(f"price 格式错误：{price_raw}")

    try:
        category_id = int(category_raw)
    except ValueError:
        raise RowError(f"category_id 格式错误：{category_raw}")
    if session.get(Category, category_id) is None:
        raise RowError(f"category_id={category_id} 不存在")

    stock = 0
    stock_raw = (row.get("stock_quantity") or "").strip()
    if stock_raw:
        try:
            stock = int(stock_raw)
        except ValueError:
            raise RowError(f"stock_quantity 格式错误：{stock_raw}")
        if stock < 0:
            raise RowError(f"stock_quantity 必须 ≥ 0：{stock_raw}")

    status_raw = (row.get("status") or "").strip() or ProductStatus.off_sale.value
    if status_raw not in {e.value for e in ProductStatus}:
        raise RowError(f"status 非法：{status_raw}")
    status = ProductStatus(status_raw)

    original_price = None
    original_raw = (row.get("original_price") or "").strip()
    if original_raw:
        try:
            original_price = Decimal(original_raw)
        except (InvalidOperation, ValueError):
            raise RowError(f"original_price 格式错误：{original_raw}")

    tags = _parse_tags(row.get("tags"))
    description = (row.get("description") or "").strip() or None

    # 按主键 sku 合并（幂等）
    prod = session.execute(select(Product).where(Product.sku == sku)).scalar_one_or_none()
    if prod is None:
        prod = Product(
            sku=sku, name=name, price=price, category_id=category_id,
            stock_quantity=stock, status=status, tags=tags,
            original_price=original_price, description=description,
        )
        session.add(prod)
        created = True
    else:
        prod.name = name
        prod.price = price
        prod.category_id = category_id
        prod.stock_quantity = stock
        prod.status = status
        prod.tags = tags
        if original_price is not None:
            prod.original_price = original_price
        if description is not None:
            prod.description = description
        created = False
    session.flush()
    return {"created": created, "sku": sku}


def import_products_csv(
    session: Session,
    csv_text: str,
    progress_callback: Optional[Callable[[int], None]] = None,
    operator: Optional[str] = None,
) -> Result:
    """导入商品 CSV。空文件明确报错；逐行校验失败记录到 report.errors，不整批失败。"""
    rows = _parse_csv(csv_text)
    if not rows:
        log(session, TransferAction.import_products, "product", TransferStatus.failed,
            operator, {"total": 0, "reason": "empty"})
        session.commit()
        return Result.failure(VALIDATION_ERROR, "空文件：无数据行")

    report = {
        "total": len(rows), "success": 0, "failed": 0,
        "created": 0, "updated": 0, "errors": [],
    }
    for idx, row in enumerate(rows):
        lineno = idx + 2  # 第 1 行是表头
        try:
            with session.begin_nested():  # 每行一个 savepoint，失败只回滚该行
                res = _import_row(session, row)
            report["success"] += 1
            if res["created"]:
                report["created"] += 1
            else:
                report["updated"] += 1
        except RowError as e:
            report["failed"] += 1
            report["errors"].append({"row": lineno, "message": str(e)})
        except Exception as e:  # 兜底：单行异常不整批失败
            report["failed"] += 1
            report["errors"].append({"row": lineno, "message": f"行错误：{e}"})
        if progress_callback:
            progress_callback(int((idx + 1) / len(rows) * 100))

    status = TransferStatus.partial if report["failed"] else TransferStatus.success
    log(session, TransferAction.import_products, "product", status, operator, {
        "total": report["total"], "success": report["success"], "failed": report["failed"],
        "created": report["created"], "updated": report["updated"],
        "errors": report["errors"][:100],
    })
    session.commit()
    return Result.success(report)
