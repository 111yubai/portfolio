"""购物车结算：把当前用户购物车转成待支付订单（下单），并清空购物车。"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..enums import LogisticsStatus, OrderStatus, PaymentMethod
from ..models import CartItem, Order, OrderItem, Product
from ..result import VALIDATION_ERROR, Result


def checkout_cart(session: Session, user_id: int) -> Result:
    """结算购物车：创建待支付订单 + 明细，清空购物车。返回订单摘要。"""
    rows = session.execute(
        select(CartItem, Product)
        .join(Product, CartItem.product_id == Product.id)
        .where(CartItem.user_id == user_id)
    ).all()
    if not rows:
        return Result.failure(VALIDATION_ERROR, "购物车为空")

    total = sum((p.price * i.quantity for i, p in rows), Decimal("0"))
    order_no = f"o{datetime.now().strftime('%Y%m%d%H%M%S')}{uuid4().hex[:4]}"
    order = Order(
        order_no=order_no, user_id=user_id, status=OrderStatus.pending,
        total_amount=total, pay_amount=total, payment_method=PaymentMethod.none,
        logistics_status=LogisticsStatus.not_shipped,
    )
    session.add(order)
    session.flush()
    for i, p in rows:
        session.add(OrderItem(
            order_id=order.id, product_id=p.id, product_name=p.name, sku=p.sku,
            unit_price=p.price, quantity=i.quantity, subtotal=p.price * i.quantity,
        ))
    session.execute(delete(CartItem).where(CartItem.user_id == user_id))
    session.commit()
    return Result.success({
        "order_no": order_no, "status": OrderStatus.pending.value,
        "total_amount": float(total), "items": len(rows),
    })
