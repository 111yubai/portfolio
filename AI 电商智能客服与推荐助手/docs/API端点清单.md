# API 端点清单 — AI 电商智能客服与推荐助手

> 机器可读唯一真源：`app/api/endpoints.json`（本文件为可读呈现，可直接喂给模板 12）。
> 权限对齐模板 10（RBAC 矩阵），错误码对齐模板 8，未列出的角色一律 deny。

## 1. 统一约定

- 成功响应：`{code: "OK", data: <payload>, message}`
- 错误响应：`{detail, error_code}`
- 错误码（模板 8）：`401` 未认证 / `403` 越权 / `404` 不存在 / `422` 校验失败 / `429` 限流 / `500` 错误
- 认证：`Authorization: Bearer <access_token>`；白名单端点无需 token
- 分页：`page`(默认 1) / `page_size`(默认 20) → 响应 `{items, total, page, page_size}`
- SSE 端点：`POST /recommend`、`POST /chat`（流式事件）
- 异步端点：`POST /reviews/analyze` → 返回 `{task_id}`，用 `GET /tasks/{task_id}` 查进度

## 2. 端点总表

| 方法 路径 | 功能 | 角色（deny by default） | 错误码 |
|---|---|---|---|
| POST /auth/register | 注册 | anonymous | 422 |
| POST /auth/login | 登录 | anonymous | 401,422 |
| POST /auth/refresh | 刷新 token | anonymous | 401,422 |
| GET /health | 探活 | anonymous | — |
| GET /products | 商品列表/搜索（分页） | customer,agent,admin | 401,422 |
| GET /products/{id} | 商品详情 | customer,agent,admin | 401,404 |
| POST /products | 创建商品 | admin | 401,403,422 |
| PUT /products/{id} | 更新商品 | admin | 401,403,404,422 |
| DELETE /products/{id} | 删除商品 | admin | 401,403,404 |
| POST /recommend | 商品推荐（SSE） | customer,admin | 401,403,422 |
| GET /cart | 购物车 | customer,admin | 401,403 |
| POST /cart/items | 加入购物车 | customer,admin | 401,403,404,422 |
| PUT /cart/items/{id} | 改购物车条目 | customer,admin | 401,403,404,422 |
| DELETE /cart/items/{id} | 删购物车条目 | customer,admin | 401,403,404 |
| GET /orders | 订单列表（分页） | customer,agent,admin | 401,422 |
| GET /orders/{id} | 订单+物流查询 | customer,agent,admin | 401,403,404 |
| POST /reviews | 写评价 | customer,admin | 401,403,404,422 |
| GET /products/{id}/reviews | 商品评价列表（分页） | agent,admin | 401,404 |
| POST /reviews/analyze | 评价分析（异步） | agent,admin | 401,403,404,422 |
| GET /tickets | 工单列表（分页） | customer,agent,admin | 401,422 |
| POST /tickets | 创建工单 | customer,agent,admin | 401,422 |
| POST /tickets/refund | 发起退款工单（审批门） | customer | 401,403,404,422 |
| GET /tickets/{id} | 工单详情 | customer,agent,admin | 401,403,404 |
| POST /tickets/{id}/approve | 审批退款（通过） | agent,admin | 401,403,404 |
| POST /tickets/{id}/reject | 审批退款（打回） | agent,admin | 401,403,404 |
| POST /tickets/{id}/reply | 工单回复 | agent,admin | 401,403,404 |
| POST /tickets/{id}/escalate | 工单升级转人工 | agent,admin | 401,403,404 |
| POST /chat | 售后问答（SSE） | customer,agent,admin | 401,422 |
| GET /tasks/{task_id} | 查询异步任务进度 | customer,agent,admin | 401,404 |

> 全局错误码：`429`（限流）、`500`（服务器错误）适用于所有端点。

## 3. 请求/响应字段明细（关键端点）

### 认证
| 端点 | 请求体字段 | 响应 data 字段 |
|---|---|---|
| POST /auth/login | username(string,必填)、password(string,必填) | access_token(string)、refresh_token(string)、token_type(string,=Bearer)、user(object) |
| POST /auth/register | username(string,必填)、password(string,必填)、email(string,选填) | user(object) |
| POST /auth/refresh | refresh_token(string,必填) | access_token(string)、token_type(string,=Bearer) |

### 商品 / 推荐
| 端点 | 请求 | 响应 data |
|---|---|---|
| GET /products | query: keyword(string)、category_id(int)、page(int=1)、page_size(int=20) | items(array)、total(int)、page、page_size |
| POST /products | sku(string)、name(string)、price(decimal)、category_id(int)、stock_quantity(int=0) | product(object) |
| PUT /products/{id} | path id(int)；body name/price/stock_quantity(均选填) | product(object) |
| POST /recommend | query(string,必填)、top_k(int=5) | SSE: recommend(items[]、excluded[]) → done(message) |

### 购物车
| 端点 | 请求 | 响应 data |
|---|---|---|
| GET /cart | — | items(array) |
| POST /cart/items | product_id(int,必填)、quantity(int=1) | product_id、quantity |
| PUT /cart/items/{id} | path id(int)；body quantity(int)、selected(bool) | item(object) |
| DELETE /cart/items/{id} | path id(int) | deleted_id(int) |

### 订单
| 端点 | 请求 | 响应 data |
|---|---|---|
| GET /orders | query status(string,枚举订单7态)、page、page_size | items(array)、total、page、page_size |
| GET /orders/{id} | path id(int) | order(object)、logistics(object) |

### 评价
| 端点 | 请求 | 响应 data |
|---|---|---|
| POST /reviews | product_id(int)、rating(int,1~5)、content(string)、images(array) | review(object) |
| GET /products/{id}/reviews | path id(int)、query page/page_size | items(array)、total、page、page_size |
| POST /reviews/analyze | product_id(int) | task_id(string)【异步】 |

### 工单 / 审批门
| 端点 | 请求 | 响应 data |
|---|---|---|
| GET /tickets | query status(string,枚举工单6态)、page、page_size | items(array)、total、page、page_size |
| POST /tickets | order_id(int)、type(string,枚举 refund/return/exchange/complaint/inquiry)、reason(string) | ticket_id(string)、status(string) |
| POST /tickets/refund | order_id(int,必填)、reason(string,必填)、refund_amount(decimal) | ticket_id(string)、gate_status(string,=pending) |
| POST /tickets/{id}/approve | path id(string)；body note(string) | gate_status(string,=approved) |
| POST /tickets/{id}/reject | path id(string)；body note(string) | gate_status(string,=rejected) |
| POST /tickets/{id}/reply | path id(string)；body content(string) | ticket_id(string) |
| POST /tickets/{id}/escalate | path id(string) | ticket_id(string)、escalated(bool) |

### 售后问答 / 任务
| 端点 | 请求 | 响应 data |
|---|---|---|
| POST /chat | message(string,必填)、session_id(string) | SSE: delta(content) → citations(sources[]) → done(message) |
| GET /tasks/{task_id} | path task_id(string) | task_id、status(string,pending/running/success/failed)、progress(int)、result(object) |

## 4. 行级收窄（与模板 10 一致）

- `customer`：订单/购物车/工单/评价只访问本人（`user_id == 自己`）；越界 → 403
- `agent`：工单只访问被分派（`assigned_agent_id == 自己`）；订单/商品/评价只读
- `admin`：不受限
