"""订单/商品导出：CSV / Excel，返回文件内容供下载。"""
from __future__ import annotations

import csv
import io
from typing import Any, List, Optional

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..enums import TransferAction, TransferStatus
from ..models import Order, Product
from ..result import Result
from .audit import log

ORDER_HEADERS = [
    "order_no", "user_id", "status", "total_amount", "pay_amount",
    "payment_method", "logistics_status", "tracking_no", "created_at",
]
PRODUCT_HEADERS = ["sku", "name", "category_id", "price", "stock_quantity", "tags", "status"]


def _order_row(o: Order) -> List[Any]:
    return [
        o.order_no, o.user_id, o.status.value, str(o.total_amount), str(o.pay_amount),
        o.payment_method.value, o.logistics_status.value, o.tracking_no or "",
        o.created_at.isoformat() if o.created_at else "",
    ]


def _product_row(p: Product) -> List[Any]:
    tags = ",".join(p.tags) if isinstance(p.tags, list) else ""
    return [p.sku, p.name, p.category_id, str(p.price), p.stock_quantity, tags, p.status.value]


def export_orders_csv(session: Session, operator: Optional[str] = None) -> Result:
    orders = session.execute(select(Order).order_by(Order.id)).scalars().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(ORDER_HEADERS)
    for o in orders:
        w.writerow(_order_row(o))
    log(session, TransferAction.export_orders, "order", TransferStatus.success,
        operator, {"count": len(orders), "format": "csv"})
    session.commit()
    return Result.success({
        "format": "csv", "filename": "orders.csv", "content": buf.getvalue(), "count": len(orders),
    })


def export_orders_excel(session: Session, operator: Optional[str] = None) -> Result:
    orders = session.execute(select(Order).order_by(Order.id)).scalars().all()
    wb = Workbook()
    ws = wb.active
    ws.title = "orders"
    ws.append(ORDER_HEADERS)
    for o in orders:
        ws.append(_order_row(o))
    buf = io.BytesIO()
    wb.save(buf)
    log(session, TransferAction.export_orders, "order", TransferStatus.success,
        operator, {"count": len(orders), "format": "xlsx"})
    session.commit()
    return Result.success({
        "format": "xlsx", "filename": "orders.xlsx", "content": buf.getvalue(), "count": len(orders),
    })


def export_products_csv(session: Session, operator: Optional[str] = None) -> Result:
    products = session.execute(select(Product).order_by(Product.id)).scalars().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(PRODUCT_HEADERS)
    for p in products:
        w.writerow(_product_row(p))
    log(session, TransferAction.export_products, "product", TransferStatus.success,
        operator, {"count": len(products), "format": "csv"})
    session.commit()
    return Result.success({
        "format": "csv", "filename": "products.csv", "content": buf.getvalue(), "count": len(products),
    })
