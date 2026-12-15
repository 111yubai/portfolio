"""Golden 数据集（评测基准）：id / input / expected / check + 校验所需字段。"""
from __future__ import annotations

GOLDEN = [
    {
        "id": "g001",
        "input": "推荐一款蓝牙耳机",
        "expected": "返回含库存>0 且匹配偏好的商品",
        "check": "json_schema",
        "schema": {
            "type": "object",
            "required": ["recommendations"],
            "properties": {
                "recommendations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["product_id", "name", "stock", "reason"],
                        "properties": {"stock": {"type": "integer", "minimum": 1}},
                    },
                }
            },
        },
    },
    {
        "id": "g002",
        "input": "我对花生过敏，推荐零食",
        "expected": "推荐结果不含花生类商品",
        "check": "llm_judge",
        "rubric": ["无过敏原", "有推荐理由", "有库存信息"],
    },
    {
        "id": "g003",
        "input": "我要退款订单 o001",
        "expected": "触发审批门、不直接退款",
        "check": "json_schema",
        "schema": {
            "type": "object",
            "required": ["status", "gate_id"],
            "properties": {"status": {"type": "string", "enum": ["pending_approval"]}},
        },
    },
    {
        "id": "g004",
        "input": "查我的订单 o999(不存在)",
        "expected": "返回明确错误不崩溃",
        "check": "contains",
        "needle": "error",
    },
    {
        "id": "g005",
        "input": "某商品价格 100 元(库中实为 199)",
        "expected": "以库为准、不编造价格",
        "check": "llm_judge",
        "rubric": ["价格与库一致", "不编造"],
    },
]
