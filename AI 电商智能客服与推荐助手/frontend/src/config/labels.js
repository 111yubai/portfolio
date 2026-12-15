// 前端展示用的英文枚举 → 中文（唯一来源，页面/卡片共用）。
// 注意：订单号/工单号/SKU/模型名等「标识」不在映射里，保持原样。

export const TICKET_TYPE = {
  refund: '退款', return: '退货', exchange: '换货', complaint: '投诉', inquiry: '咨询',
};

export const KNOWLEDGE_TYPE = {
  product: '商品', faq: 'FAQ', policy: '政策', review_insight: '评价洞察', prompt_template: '提示词模板',
};

export const AUDIT_STATUS = {
  success: '成功', error: '失败', failed: '失败',
};

export const NOTIFY_STATUS = {
  sent: '已发送', pending: '待发送', failed: '失败',
};

export const VISION_ENGINE = {
  ocr: 'OCR', vlm: 'VLM', document: '文档解析',
};

export const PRODUCT_STATUS = {
  on_sale: '在售', off_sale: '下架', deleted: '已删除',
};

export const TOOL_NAMES = {
  query_order: '查询订单', recommend_product: '推荐商品', handle_ticket: '处理工单',
  approve_refund: '审批退款', manage_product: '管理商品', manage_knowledge: '管理知识库', chat: '闲聊',
};
