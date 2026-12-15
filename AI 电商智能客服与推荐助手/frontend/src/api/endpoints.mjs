// 端点清单（对齐模板 11 的 endpoints.json，不硬编码拼错）
export const ENDPOINTS = {
  // 白名单（无需认证）
  login: '/auth/login',
  register: '/auth/register',
  refresh: '/auth/refresh',
  health: '/health',
  // 商品 / 评价
  products: '/products',
  product: (id) => `/products/${id}`,
  productReviews: (id) => `/products/${id}/reviews`,
  reviews: '/reviews',
  reviewAnalyze: '/reviews/analyze',
  // 订单 / 购物车
  orders: '/orders',
  order: (id) => `/orders/${id}`,
  cart: '/cart',
  cartItems: '/cart/items',
  cartItem: (id) => `/cart/items/${id}`,
  // 工单 / 审批
  tickets: '/tickets',
  ticket: (id) => `/tickets/${id}`,
  refund: '/tickets/refund',
  approve: (id) => `/tickets/${id}/approve`,
  reject: (id) => `/tickets/${id}/reject`,
  escalate: (id) => `/tickets/${id}/escalate`,
  // 推荐 / 对话 / 多模态 / 任务 / 提权
  recommend: '/recommend',
  chat: '/chat',
  v1Chat: '/v1/chat',
  v1ChatApprove: '/v1/chat/approve',
  v1ChatResume: '/v1/chat/resume',
  visionUpload: '/vision/upload',
  visionReview: (id) => `/vision/tasks/${id}/review`,
  task: (id) => `/tasks/${id}`,
  breakglass: '/auth/breakglass',
};
