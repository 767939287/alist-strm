# 开发说明（重写版）

本仓库当前在 `rewrite` 分支重写，`main` 保留原版可随时对照。
完整设计见 [PLAN.md](PLAN.md)。

## 目录

```
backend/    FastAPI + SQLAlchemy(async) + Alembic
frontend/   Vue 3 + Vite + TypeScript + Element Plus
docker/     Dockerfile 与 compose
```

## 后端

```bash
cd backend
python3 -m venv .venv
# 国内源（清华）
.venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -e ".[dev]"
.venv/bin/uvicorn app.main:app --reload --port 5000
```

> 依赖版本在 `pyproject.toml` 中为范围；如果拉取慢，可用国内镜像并钉版本（见 M0 提交记录）。

- 首次启动会自动执行 Alembic 迁移，并生成 `data/secret.key`、`data/setup_token`。
- 浏览器访问 `http://127.0.0.1:5000`，首次进入是“初始化管理员”页；**需要启动日志里的“首次初始化令牌”**（或设置 `AS_SETUP_TOKEN`）。
- 也可用 `AS_ADMIN_USERNAME` / `AS_ADMIN_PASSWORD` 在首次启动时直接建号，跳过引导页。
- 调试模式：`AS_DEBUG=true`，开启 `/api/docs`。

测试：

```bash
cd backend
.venv/bin/pytest -q
```

## 前端

```bash
cd frontend
# .npmrc 已指向 npmmirror
npm install      # 或 pnpm install
pnpm install
pnpm dev        # http://127.0.0.1:5173 ，/api 代理到 5000
pnpm build      # vue-tsc 类型检查 + 产物到 frontend/dist
```

后端检测到 `frontend/dist` 会直接托管静态文件，所以生产模式只需跑后端。

## Docker

```bash
docker compose -f docker/docker-compose.yml up -d --build
# 访问 http://<host>:5088
```

卷：`data -> /config`、`strm -> /strm`、`logs -> /logs`。

> 根目录的旧 `Dockerfile` 属于原版 Flask 应用；重写版请使用 `docker/Dockerfile`（compose 已指向它）。

## 当前进度（M0）

- [x] 登录 / 首启引导 / 会话
- [x] 存储、任务 CRUD（驱动连接与任务引擎为 M1）
- [x] 任务名与输出目录解耦（输出目录可相对/绝对、不锁前缀，带路径校验）
- [x] 插件开关、STRM 设置
- [x] SmartStrm 风格布局（侧栏 + 浅灰底 + 卡片 + 表格）
- [x] 暗色模式（跟随系统 + 手动切换，侧栏/登录页可切换）
- [ ] OpenList / WebDAV 适配层（M1）
- [ ] 任务引擎与 SSE 实时日志（M1/M2）
