# AI 电商智能客服与推荐助手

一套完整的电商智能客服与推荐系统：**FastAPI 后端 + React 前端 + 真实 LLM 编排（Agent / 工具调用 / 审批门 / RAG / 多模态）**，覆盖从商品、订单、售后工单到智能对话、个性化推荐的完整链路。

## 功能总览

- **智能客服**：流式 SSE 对话（`/v1/chat`），LLM 工具调用（查单 / 推荐 / 工单），破坏性操作走**人工审批门**，会话落库 + 断线续跑。
- **商品推荐**：LLM 结构化输出（Pydantic schema + 校验兜底）+ 关键词/向量检索。
- **售后**：退款/退货工单 + 审批门（状态机）、评价分析、物流查询。
- **护栏与安全**：四层护栏（前置条件/限流/去重/审批）、persona 角色白名单、RBAC 行级权限、提示注入防护、break-glass 临时提权。
- **可观测性**：structlog 结构化日志、LLM 指标（`/metrics` Prometheus）、成本/错误率告警。
- **配置外置化**：工具/策略/提示词从 `configs/` 读取，改配置不改代码。

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.11 · FastAPI · SQLAlchemy 2.x · Alembic · Celery/Redis |
| 数据库 | SQLite（开发） / MySQL（生产） |
| LLM | DeepSeek / Qwen（文本）、text-embedding-v3（嵌入）、Mimo / GLM-4V（视觉）、百度 OCR |
| 检索 | ChromaDB + 纯 Python 关键词倒排索引 |
| 前端 | React 18 · Ant Design 5 · Vite · react-router 7 · ECharts · KaTeX · axios |
| 测试 | pytest（后端）· Vitest（前端）· Evals 评测体系 |
| 部署 | Docker + docker-compose + Nginx |

## 目录结构

```
├── app/                # 后端
│   ├── api/            #   FastAPI 端点 / 鉴权 / 信封
│   ├── llm/            #   LLM 分链客户端 + 流式 + 结构化输出
│   ├── tools/          #   工具目录 + 护栏 + 注册表
│   ├── rag/            #   向量检索（ChromaDB + 关键词）
│   ├── persona/        #   角色系统（yaml 配置）
│   ├── vision/         #   多模态 OCR/VLM 降级链
│   ├── services/       #   业务逻辑（退款/推荐/问答）
│   ├── tasks/          #   异步任务（Celery/进程内）
│   └── ...
├── frontend/           # 前端（React + AntD）
├── configs/            # 外置配置：tools.json / policies.json / prompts.json
├── prompts/            # 提示词模板（recommend / sentiment）
├── alembic/            # 数据库迁移
├── evals/              # Evals 评测体系
├── tests/              # 后端测试
├── Dockerfile          # 后端镜像
├── docker-compose.yml  # 一键编排
└── .env.example        # 环境变量样例
```

## 快速开始（本地开发）

### 1. 后端

```bash
# 建议 Python 3.11
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt

# 配置环境变量（填入 LLM / OCR 等 key）
cp .env.example .env

# 建表（二选一）
alembic upgrade head                              # 用迁移
python -c "from app.db import init_db; init_db()"  # 快速 create_all

# 可选：写入演示种子数据（幂等），生成演示账号（密码均为 secret123）：
#   admin(管理员) / agent001(客服) / alice(客户)
python -m app.seed

# 启动（默认 8000 端口，--reload 热更新）
uvicorn app.api.main:app --reload
```

验证：访问 `http://localhost:8000/health` 返回 `{"code":"OK",...}`；接口文档在 `http://localhost:8000/docs`。

### 2. 前端

```bash
cd frontend
npm install
npm run dev        # Vite 开发服务器（默认 5173），已代理到 localhost:8000
```

前端默认直连 `http://localhost:8000`（`frontend/src/api/client.mjs` 的 `BASE_URL`，可用 `VITE_API_BASE_URL` 覆盖）。打开 `http://localhost:5173`，登录后即可使用智能客服。

## Docker 部署（一键）

```bash
# 生产环境先准备 .env（JWT_SECRET + 各类 API key）
cp .env.example .env

# 一键构建并启动：mysql + redis + backend + celery-worker + frontend(nginx)
docker compose up -d --build
```

- 前端：`http://localhost`（Nginx 托管 + `/api` 反代后端）
- 后端：`http://localhost:8000`（Swagger `/docs`）
- 监控：`http://localhost:8000/metrics`（Prometheus）、`/health`（存活）、`/health/ready`（就绪）

镜像说明：
- `Dockerfile` — 后端（Python 3.11-slim + uvicorn，含 HEALTHCHECK）。
- `frontend/Dockerfile` — 多阶段构建（node build → nginx 静态托管）。
- `.env` 不进镜像；凭据全部经环境变量注入。

## 配置说明

### 环境变量（`.env`）

| 变量 | 说明 | 默认 |
|---|---|---|
| `DATABASE_URL` | 数据库连接（生产 `mysql+pymysql://...`） | `sqlite:///./app.db` |
| `JWT_SECRET` | 生产必须改强随机值 | `dev-secret-change-me` |
| `CELERY_ENABLED` | 异步任务走 Celery（需 redis + worker） | `false` |
| `DEEPSEEK_API_KEY` / `QWEN_API_KEY` | 文本 LLM | 空（无 key 降级兜底） |
| `TEXT_EMBEDDING_API_KEY` | 向量嵌入 | 空（降级关键词） |
| `MIMO_VLM_API_KEY` / `GLM4V_API_KEY` | 视觉 VLM | 空 |
| `BAIDU_OCR_API_KEY` / `_SECRET_KEY` | 百度 OCR | 空 |
| `SMTP_HOST` / `_PORT` / `_USERNAME` / `_PASSWORD` | 通知 Email 渠道（未配置则 no-op） | 空 |

### 外置配置（`configs/`）

| 文件 | 内容 |
|---|---|
| `configs/tools.json` | 工具元数据（persona 白名单 / call_limit / 破坏性 / 参数 / 返回） |
| `configs/policies.json` | 审批清单 + 前置条件映射 |
| `configs/prompts.json` | 售后问答 system prompt |

另有：`app/persona/configs/*.yaml`（角色）、`app/rbac/policy.json`（权限矩阵）、`app/scheduler/jobs.json`（定时任务）、`app/api/endpoints.json`（端点清单）。

## 测试

```bash
# 后端（pytest，414 用例）
pytest

# 前端（Vitest，92 用例）
cd frontend && npm test

# Evals 评测体系（L1/L2/L3 分层 + 基线对比）
python scripts/run_evals.py --tier all --json --output evals/latest.json --compare evals/baseline.json
```

## 核心链路

1. **流式对话**：`POST /v1/chat`（SSE）→ LLM 流式 tool-calling → 工具经四层护栏 → 破坏性操作挂审批门 → `POST /v1/chat/approve` + `POST /v1/chat/resume` 续跑；消息持久化到 `agent_sessions` / `agent_messages`，断线可恢复。
2. **退款审批**：`POST /tickets/refund`（建工单 + 审批门）→ `POST /tickets/{id}/approve|reject`（状态机 `paid→refunding→cancelled` / 打回恢复）。
3. **推荐**：`POST /recommend`（SSE）→ 检索召回 + LLM 结构化输出（JSON Schema + 交叉校验兜底）。
4. **多模态**：`POST /vision/upload` → 落盘 → 异步 OCR → VLM 降级链 → 低置信人工复核。

## 文档

- `docs/功能设计文档.md` — 功能与模板映射
- `docs/数据模型-模板3.md` — 数据模型
- `docs/API端点清单.md` — 端点契约
- `docs/权限矩阵-RBAC.md` — 权限设计
- `README-DB.md` / `README-RAG.md` — 数据库层 / 检索层实现说明
