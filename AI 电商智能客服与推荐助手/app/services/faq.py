"""售后 FAQ 知识数据（问题/关键词/回答/来源）。

向量索引与检索统一走 ``app.services.knowledge``（持久化 ChromaDB，多集合召回）。
"""
from __future__ import annotations

FAQ_ITEMS: list[dict] = [
    {"question": "如何申请退款", "keywords": ["退款", "退钱", "申请退款"],
     "answer": "请在「我的订单」找到对应订单，点击「退款」，选择原因提交，客服审批通过后原路退回。",
     "source": "faq_refund"},
    {"question": "如何查询物流", "keywords": ["物流", "快递", "发货", "运单", "到哪"],
     "answer": "在「我的订单」详情中可查看物流公司和运单号，并跟踪物流轨迹。",
     "source": "faq_logistics"},
    {"question": "退货流程", "keywords": ["退货", "寄回", "退换", "换货"],
     "answer": "先发起退货工单，客服审批后按地址寄回，仓库签收后退款。",
     "source": "faq_return"},
    {"question": "发票", "keywords": ["发票", "开票", "电子发票"],
     "answer": "下单时可申请电子发票，开具后发送到您的邮箱。",
     "source": "faq_invoice"},
    {"question": "多久发货", "keywords": ["发货", "时效", "多久", "什么时候"],
     "answer": "现货商品付款后 48 小时内发货，预售商品以商品页标注时间为准。",
     "source": "faq_shipping_time"},
    {"question": "七天无理由退货", "keywords": ["七天", "无理由", "7天", "退换"],
     "answer": "支持签收后 7 天内无理由退货，商品需保持完好、不影响二次销售。",
     "source": "faq_7day"},
    {"question": "优惠券怎么用", "keywords": ["优惠券", "优惠", "券", "折扣"],
     "answer": "结算页选择可用优惠券即可抵扣，优惠券不可叠加、过期作废。",
     "source": "faq_coupon"},
    {"question": "如何取消订单", "keywords": ["取消", "订单取消", "不要了"],
     "answer": "未发货订单可在「我的订单」中直接取消；已发货订单请联系客服处理。",
     "source": "faq_cancel"},
    {"question": "如何联系人工客服", "keywords": ["人工", "客服", "联系", "转人工"],
     "answer": "在智能客服对话中点「转人工」，或在工作时间联系在线客服。",
     "source": "faq_contact"},
]

FAQ_BY_SOURCE: dict[str, dict] = {item["source"]: item for item in FAQ_ITEMS}
