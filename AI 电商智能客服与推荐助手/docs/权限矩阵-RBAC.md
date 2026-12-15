# 权限矩阵（RBAC）— AI 电商智能客服与推荐助手

> 唯一真源：`app/rbac/policy.json`（本文件为可读呈现，可直接喂给模板 10）。
> **安全默认：未列出的 (角色, 资源, 操作) 组合一律 deny。**

## 1. 角色 / 资源 / 操作清单

| 维度 | 清单 |
|---|---|
| 角色（3） | `customer` / `agent` / `admin` |
| 资源（6，对齐模板 3 业务对象） | `user` / `product` / `order` / `cart` / `review` / `ticket` |
| 操作（7） | 通用 `read` / `write` / `delete` + 业务动作 `recommend`（推荐）/ `refund`（退款）/ `reply`（回复）/ `escalate`（升级） |

## 2. 角色 × 资源 × 操作 白名单矩阵

> 单元格内为**允许**的操作；空白/未列出 = **禁止（deny）**。

| 角色 \ 资源 | user | product | order | cart | review | ticket |
|---|---|---|---|---|---|---|
| **admin** | read·write·delete | read·write·delete·recommend | read·write·delete·refund | read·write·delete | read·write·delete | read·write·delete·refund·reply·escalate |
| **agent** | — | read | read | — | read | read·write·reply·escalate·refund |
| **customer** | read | read·recommend | read | read·write·delete | write | read·write·refund |

业务动作语义说明：
- `recommend`：商品推荐（customer 导购 + admin 全量；agent 禁止）
- `refund`：customer=发起退款工单；agent=发起退款审批；admin=订单/工单全量退款
- `reply` / `escalate`：仅 agent/admin（工单回复与升级）；customer 禁止

## 3. 数据范围收窄（行级权限，单独判定）

> 资源级「允许」之外，还需过行级范围；越界一律返回 **403**，不靠角色名隐式判断。

| 角色 | user | product | order | cart | review | ticket |
|---|---|---|---|---|---|---|
| **customer** | own | all | own | own | own | own |
| **agent** | none | all | all | none | all | **assigned** |
| **admin** | all | all | all | all | all | all |

范围取值：
- `all`：该资源所有行（无收窄）
- `own`：属主行（`user_id == 当前用户`；user 资源为 `id == 当前用户`）
- `assigned`：被分派行（`assigned_agent_id == 当前 agent`）
- `none`：不可访问任何行（资源级已 deny）

## 4. 判定顺序

1. **资源级**：`check_permission(role, resource, operation)` — 不在白名单 → `deny`（403）。
2. **行级**：`can_access_row(role, resource, current_user_id, owner_id=…, assigned_agent_id=…)` — 越界 → `403`。
3. 两者都通过才放行。

## 5. 与模板 3 / 决策清单对齐核对

- 角色 = 模板 3 `customer/agent/admin` ✅
- 资源 = 模板 3 六大业务对象 `User/Product/Order/Cart/Review/Ticket` ✅
- 操作 = 通用 read/write/delete + 业务动作 recommend/refund/reply/escalate ✅
- 行级收窄 = customer 本人 / agent 被分派 / admin 不受限 ✅
- 补充说明：`customer` 无独立 `review:read`，评价读取经 `product` 资源内嵌返回（评价为公开内容）。

## 6. 程序化接口

```python
from app.rbac import check_permission, can_access_row

check_permission("customer", "order", "delete")          # False（默认 deny）
check_permission("agent", "ticket", "escalate")          # True
can_access_row("customer", "order", 1, owner_id=2)       # False（查他人订单 → 403）
can_access_row("agent", "ticket", 5, assigned_agent_id=5)  # True
```
