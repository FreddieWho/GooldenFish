# XACP — 闲鱼自动化控制平面

Xianyu Automation Control Plane (XACP) 是一个面向自有闲鱼账号的自动化控制平面，
用于统一前后台管理账号登录态、商品操作、实时消息、订单事件、测试性自动回复与数字交付。

> 当前阶段：Phase 1 — 基础架构（后端骨架 + 数据模型 + Adapter 抽象层 + 工具 + Docker + 迁移）
> 详见 `XACP_AUTOMATION_FRONTEND_BACKEND_SPEC_v0.1.md`

## 技术栈

| 层 | 技术 |
|----|------|
| 后端 | Python 3.13, FastAPI, SQLAlchemy 2.x, Alembic, asyncpg, Pydantic v2 |
| 缓存/队列 | Redis 7, Dramatiq |
| 数据库 | PostgreSQL 16 (JSONB) — 开发期可回退 SQLite 验证 |
| 前端 | Vue 3 + TypeScript + Vite + Pinia + Element Plus (Phase 4) |
| 部署 | Docker Compose |

## 目录结构

```
xacp/
├── backend/
│   ├── app/
│   │   ├── core/           # 基础：Base/常量/安全/日志/幂等/去重/状态机/结果/db_types
│   │   ├── models/         # 18 张 ORM 表 (spec §11) + outbox_actions
│   │   ├── adapters/       # Adapter Gateway: Protocol + 标准输出 + 注册中心 + 4 个 stub
│   │   ├── api/            # REST 路由 (Phase 4)
│   │   ├── services/       # 领域服务 (Phase 2-3)
│   │   ├── workers/        # 后台任务 (Phase 2-3)
│   │   ├── config.py       # pydantic-settings 配置
│   │   ├── database.py     # 异步引擎 + 会话
│   │   └── main.py         # FastAPI 入口
│   ├── alembic/            # 迁移 (env.py 支持 PG 异步 / SQLite 同步)
│   ├── tests/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── pyproject.toml
├── frontend/               # Vue3 (Phase 4)
├── docker-compose.yml
├── .env.example            # 配置模板 (复制为 .env 使用)
└── .gitignore
```

## 快速开始

### 本地开发（无需 Docker）

```bash
cd xacp/backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 本地用 SQLite 验证（开发期回退）
export XACP_DB_URL="sqlite:///./dev.db"
alembic upgrade head
python -m app.main   # 或 uvicorn app.main:app --reload

# 生产用 PostgreSQL
# 在 .env 设置 DATABASE_URL 为 postgresql+asyncpg://...
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Docker Compose

```bash
cd xacp
cp .env.example .env          # 按需修改
docker compose up --build
```

- Web: http://localhost:5173
- API: http://localhost:8000 (docs: /docs)

## 设计要点（对应 spec）

- **事件先落盘** (§4.1)：`raw_platform_events` 先持久化再处理
- **恰好一次效果** (§4.3)：幂等键 + 唯一约束（`test_fulfillments`, `item_operations`, `messages`, `raw_platform_events`）
- **Adapter 可替换** (§4.5, §9.2)：`XianyuAdapter` Protocol + `AdapterResult` 标准输出 + 错误分类
- **状态机约束** (§9.7)：订单 `PENDING_PAYMENT` 不得直接进入 `FULFILLED` 等
- **凭证加密** (§16.1)：envelope encryption，日志脱敏

## 项目状态

| Phase | 内容 | 状态 |
|-------|------|------|
| 1 | 基础架构 | ✅ 完成 |
| 2 | 核心领域服务 | ⏳ 待开始 |
| 3 | 控制与智能层 | ⏳ 待开始 |
| 4 | API 与前端 | ⏳ 待开始 |
| 5 | 部署与验证 | ⏳ 待开始 |
