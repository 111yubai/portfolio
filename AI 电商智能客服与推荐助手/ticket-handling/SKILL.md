---
name: ticket-handling
description: 电商售后工单处理（退款/退货/投诉）——创建退款工单、查询订单、升级工单转人工
version: 1.0.0
author: ecommerce-agent-team
metadata:
  domain: ecommerce-after-sale
  base_url: http://localhost:8000
  personas: [customer, agent]
---

# 电商售后工单处理

## Overview

本技能面向电商售后场景，通过调用后端 `http://localhost:8000` 的 REST 接口，处理三类售后诉求：**创建退款工单**、**查询订单**、**升级工单转人工**。所有工具返回 JSON；失败一律返回 `{"error": "具体原因"}`，不向上抛异常。

工具清单：

| 工具 | 类型 | 后端端点 | 说明 |
|------|------|----------|------|
| `create_refund_ticket` | 新建 | `POST /tickets/refund` | 创建退款工单（进入审批门，不自动退款） |
| `query_order` | 复用已有 | `GET /orders/{order_id}` | 查询订单状态与物流进度 |
| `escalate_ticket` | 新建 | `POST /tickets/{ticket_id}/escalate` | 升级工单转人工 |

## Tools

### create_refund_ticket

- 输入：`order_id`(int, 必填, ≥1)、`refund_type`(enum `no_reason`/`quality`, 必填)、`reason`(str, 必填, 1~200)、`evidence`(str, 可选)、`refund_amount`(number, 可选, >0)
- 输出：`{"ticket_id": str, "gate_status": enum, "needs_human_review": bool}`
- 语义：仅创建工单并挂审批门，**不执行退款**；退款由 agent 审批后由后端回写订单状态。

### query_order

- 输入：`order_id`(str, 必填, 8~32，订单号)
- 输出：`{"status": "FOUND", "order": {id, state, items, total, logistics{carrier, tracking_no, latest}}}`
- 语义：只查已有订单，不推荐商品。

### escalate_ticket

- 输入：`ticket_id`(str, 必填)、`level`(enum `general`/`serious`/`urgent`, 默认 `general`)
- 输出：`{"ticket_id": str, "escalated": bool, "level": enum}`
- 语义：升级工单转人工；`urgent` 立即转人工。

## Rules

- **退款条件**：仅两类——`no_reason`（7 天无理由）与 `quality`（质量问题）。
- **质量问题需凭证**：`refund_type=quality` 时 `evidence` 必填，否则拒绝并提示。
- **投诉分级**：`general`（一般）/ `serious`（严重）/ `urgent`（紧急）。`urgent` 立即转人工，优先处理。
- **不自动退款**：退款工单只进入审批门，资金/库存写操作由后端审批流完成。

## Output Format

- 成功返回与 `tools.yaml` 中各工具 `output_schema` 一致（字段、类型、枚举写全）。
- 失败统一返回 `{"error": "<具体原因>"}`：参数缺失/非法、后端超时、后端 HTTP 错误、后端返回非 JSON、未知工具、工具执行异常。
- 空列表（如 `items: []`）返回空结构，不视为错误。

## Limitations

- 只读工具不触发资金/库存变更；退款类工具仅建单，需审批门，不自动退款。
- 后端为 `http://localhost:8000`，需有效的 JWT（`token`）；无 token 时后端返回 401 会以 `{"error": ...}` 呈现。
- 订单查询当前按「订单号」语义实现；后端 `/orders/{order_id}` 若为整型主键，需后端补齐订单号解析（本技能仅负责客户端封装与错误兜底）。
- 本技能不处理评价分析、商品推荐、商品/知识库管理（其他技能职责）。
