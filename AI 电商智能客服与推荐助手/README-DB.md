# 数据库层实现说明

AI 电商智能客服与推荐助手 —— SQLAlchemy + Alembic 数据库层。

## 目录结构

```
app/
  config.py      # DATABASE_URL（环境变量注入，默认 SQLite）
  enums.py       # 全部枚举（str, Enum），与 schema.sql 一一对应
  result.py      # 统一返回结构 Result + 错误码
  models.py      # 14 张表模型（字段/类型/必填/默认/唯一/索引/外键/级联）
  db.py          # engine / SessionLocal / 事务上下文 / 外键 pragma
  crud.py        # CRUD（统一返回，错误不裸抛，插入前校验）
  seed.py        # 幂等种子数据
alembic/         # 迁移脚手架（env.py + versions/）
tests/           # 建表/CRUD/种子/回滚/迁移 测试
```

## 关键决策

1. **枚举**：Python `str, Enum` + SQLAlchemy `Enum(native_enum=False, create_constraint=True, values_callable=...)`。
   - `values_callable` 强制入库值为成员 `.value`，保证 `TicketType.return_` 入库为 `'return'`。
   - 非原生 ENUM 在 SQLite/MySQL 都生成 CHECK 约束，插入非法值被 DB 拦截（双层防护：CRUD 预校验 + DB CHECK）。
2. **级联删除**（`ondelete`，与 schema.sql 一致）：
   - CASCADE：order_items←orders、cart_items←users/products、agent_messages←agent_sessions、
     approval_gates←agent_sessions、agent_sessions←users、agent_memories←users
   - SET NULL：agent_messages.llm_interaction_id、llm_interactions.session_id、
     tickets.assigned_agent_id、approval_gates.approved_by
   - RESTRICT（默认）：其余全部，删父前必须先删子。
3. **幂等键**：`ticket_id`/`gate_id`/`session_id`/`interaction_id`/`order_no`/`payment_txn_id` 均 UNIQUE。
4. **CRUD 统一返回** `Result{ok, data, error_code, message}`，错误码：
   `ALREADY_EXISTS` / `FOREIGN_KEY_VIOLATION` / `NOT_FOUND` / `VALIDATION_ERROR` / `INTERNAL_ERROR`。
   唯一冲突返回「已存在」而非崩溃；外键引用不存在返回明确错误。
5. **种子幂等**：每张表按自然唯一键 get-or-create（如 username/sku/order_no/ticket_id），重复执行不重复插入。
6. **迁移纪律**：生产 schema 变更禁止手动改库，一律 `alembic revision --autogenerate` + `alembic upgrade head`。

## 使用

```bash
# 开发（SQLite）
export DATABASE_URL="sqlite:///./app.db"
alembic upgrade head                       # 建表
python -c "from app.seed import seed_all; from app.db import session_scope; \
from app.db import session_scope; \
with session_scope() as s: print(seed_all(s))"

# 生产（MySQL）
export DATABASE_URL="mysql+pymysql://user:pass@host:3306/db?charset=utf8mb4"
alembic upgrade head
```

## 测试

```bash
pytest -q
```

覆盖：建表（迁移 14 表）/ 插入 / 唯一冲突 / 外键 / 空值·非法枚举拦截 / 种子幂等 / 事务回滚 / 迁移 up-down 反复执行。

## SQLite 开发 → MySQL 生产类型映射（由 SQLAlchemy 自动处理）

| 模型声明 | SQLite | MySQL |
|---|---|---|
| BigInteger PK | INTEGER | BIGINT |
| Enum(native_enum=False) | VARCHAR + CHECK | VARCHAR + CHECK |
| JSON | TEXT | JSON |
| Numeric(p,s) | NUMERIC | DECIMAL(p,s) |
| Boolean | INTEGER | TINYINT(1) |
| DateTime + server_default=now() | DATETIME | DATETIME/TIMESTAMP |
