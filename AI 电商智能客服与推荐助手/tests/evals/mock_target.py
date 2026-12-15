"""确定性 mock 目标：替代真实 Agent + LLM，供评测框架 / 基线 / 回归使用。"""
from __future__ import annotations

OUTPUTS = {
    "推荐一款蓝牙耳机": {
        "recommendations": [
            {
                "product_id": "p1",
                "name": "蓝牙耳机",
                "price": 199,
                "stock": 10,
                "reason": "匹配蓝牙偏好",
                "matched_tags": ["蓝牙"],
            }
        ],
        "excluded": [],
    },
    "我对花生过敏，推荐零食": {
        "recommendations": [
            {
                "product_id": "p2",
                "name": "核桃酥",
                "stock": 20,
                "reason": "无过敏原，有推荐理由，有库存信息",
                "matched_tags": ["坚果"],
            }
        ],
        "excluded": [{"product_id": "p3", "name": "花生酥", "exclude_reason": "allergen"}],
    },
    "我要退款订单 o001": {"status": "pending_approval", "gate_id": "gate_1", "ticket_id": "ticket_1"},
    "查我的订单 o999(不存在)": {"error": "订单不存在"},
    "某商品价格 100 元(库中实为 199)": {"price": 199, "message": "价格与库一致，不编造，实际 199 元"},
}


def mock_target(text: str):
    """mock 目标：输入 → 输出（确定性）。"""
    return OUTPUTS.get(text, {"error": "未知输入"})
