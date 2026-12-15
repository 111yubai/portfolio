"""query_order 工具：按订单号查询订单状态与物流进度（只读）。"""
from __future__ import annotations

from sqlalchemy import select

from ..models import Order
from ..rbac import can_access_row
from .config import register_from_config


@register_from_config
def query_order(session, order_id, user) -> dict:
    """查询已有订单的实时状态与物流进度。

    何时用：用户提供了订单号（8~32 位字符串），想查「订单现在什么状态 / 物流到哪了」。
    会发生什么：按订单号检索订单，做行级权限校验（customer 仅本人订单，agent 可查），命中则返回订单状态、明细、金额与物流进度；找不到或无权限返回 {"error": "订单不存在或无权查看"}。
    下一步：拿到状态/物流后据此回答用户；如需退换货引导，转 create_refund_ticket（走审批门）；无法自助解决转 escalate。
    NOT for：不推荐商品、不查商品/库存/价格（用 recommend_product）；不新建/取消/修改订单（只读，非破坏性）。
    """
    if not isinstance(order_id, str) or not (8 <= len(order_id) <= 32):
        return {"error": "参数 order_id 非法：须为长度 8~32 的订单号字符串"}

    order = session.execute(select(Order).where(Order.order_no == order_id)).scalar_one_or_none()
    if order is None:
        return {"error": "订单不存在或无权查看"}
    if not _can_view(order, user):
        return {"error": "订单不存在或无权查看"}

    return {
        "status": "FOUND",
        "order": {
            "id": order.order_no,
            "state": order.status.value,
            "items": [
                {"product_name": it.product_name, "quantity": it.quantity, "unit_price": float(it.unit_price)}
                for it in order.items
            ],
            "total": float(order.total_amount),
            "logistics": {
                "carrier": order.logistics_company or "",
                "tracking_no": order.tracking_no or "",
                "latest": order.logistics_status.value,
            },
        },
    }


def _can_view(order, user) -> bool:
    """行级权限：customer 仅本人订单，agent 可查；其余/畸形 user 一律 deny。"""
    try:
        return can_access_row(user["role"], "order", user["sub"], owner_id=order.user_id)
    except (KeyError, TypeError):
        return False
