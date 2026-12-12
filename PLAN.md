# alist-strm 重写计划（PLAN）

> 状态：M0–M5 已实现（2026-12-12），见 DEVELOPMENT.md
> 原仓库：https://github.com/767939287/alist-strm （AGPL-3.0，保留 LICENSE）
> 参考产品：SmartStrm v0.5.1（闭源，仅通过 CDP 观察 UI 与官方文档学习，不复制代码）

---

## 1. 目标 / 非目标

### 目标
1. **修掉“越跑越慢”**：去掉子进程雪崩、按文件 sleep、日志整文件读取、SQLite 全局共享连接。
2. **日志不再弹窗/跳页**：任务详情页内嵌 SSE 实时日志面板，可暂停、过滤、搜索、下载。
3. **真正支持 OpenList API**：令牌 / 用户名密码 / hash 三种鉴权，分页、强制刷新、签名、302 直链、失败回退 WebDAV。
4. **重写 UI**：Vue 3 + Vite + Element Plus，替代 Bootstrap + jQuery 的 22 个 Jinja 页面。
5. **对齐 SmartStrm 的核心体验**：存储管理、任务（增量/同步/目录 mtime 跳过）、存储浏览、插件、STRM 设置、Webhook（分期）。

### 非目标（明确不做）
- 不复制 SmartStrm 闭源代码、不做 Pro 授权校验破解。
- 一期不做多网盘驱动（夸克/115/天翼/迅雷/123/光鸭/移动云盘）的原生 SDK；只做 OpenList / WebDAV / 本地。
- 一期不做 TMDB 智能识别、扫码登录、飞牛刷新、封面提取（列入二期，见 §9）。
- 不改动用户已有 `/strm` 目录里已生成的 .strm 文件（迁移只读旧库）。

---

## 2. 原版代码体检（证据）

### 2.1 运行模型
- Flask 常驻 + 每次运行 `subprocess.Popen(shell=True)` 拉起 `main.py` / `strm_validator.py`（`app.py:532`、`app.py:897`）。
- 定时任务依赖系统 crontab + `/config/cron.bak`（`task_scheduler.py:10`、`task_scheduler.py:83`），命令硬编码 `/usr/local/bin/python3.9`。
- SQLite 单连接全局共享 cursor（`db_handler.py:10`）。
- 日志写 `logs/*.log`，每次启动把当前日志改名（`logger.py:12`）。

### 2.2 “越跑越慢”根因（按影响排序）

| # | 根因 | 位置 | 影响 |
|---|------|------|------|
| 1 | 子进程无锁、无去重、不回收 | `app.py:532`、`app.py:897` | 重复点击 → N 个进程同时递归 WebDAV、建本地树、抢 SQLite |
| 2 | 慢扫每个 strm 起一个 `curl` 且无超时 | `strm_validator.py:254` | 失效链接挂到 TCP 超时，进程表爆炸 |
| 3 | 每个目录/文件 `sleep(1~3s)` | `main.py:104`、`main.py:148`、`main.py:151` | 1 万文件 ≥ 2.7 小时纯睡眠 |
| 4 | 日志页 `readlines()` 整文件读 + `|safe` | `app.py:502`、`templates/logs_single.html` | 日志越大越卡；日志注入 XSS |
| 5 | 全局 SQLite 连接、无 WAL、共享 cursor | `db_handler.py:10` | 锁等待、`cursor already executing`、越跑越顿 |
| 6 | 目录树缓存整棵 JSON load/dump | `main.py:47`、`main.py:64` | 几十万节点时 IO/GC 抖动 |
| 7 | 启动即联网自动更新 + `debug=True` | `app.py:1171`、`app.py:1175` | 卡启动、覆盖代码 |
| 8 | 首页全量读取 `invalid_file_trees/*.json` | `app.py:119` | 首页转圈 |

### 2.3 顺带发现的缺陷
- `logger` 只在 `__main__` 定义，错误分支却直接使用 → `NameError`（`app.py:143` 等）。
- 版本号按字符串比较，`6.0.10 > 6.0.6` 为 False（`app.py:800`）。
- `/register` 被鉴权白名单跳过，未登录即可覆盖管理员账号密码（`app.py:44`、`app.py:66`）。
- `secret_key` 硬编码（`app.py:19`）；数据库密码明文（`db_handler.py:26`）。
- `get_all_configurations` 重复定义（`db_handler.py:105`、`db_handler.py:127`）。

### 2.4 OpenList 兼容性实测
- OpenList 的 admin token 是**原样**比较 `Authorization` 头（源码 `server/middlewares/auth.go`），加 `Bearer ` 会 401；原版 `main.py:316` 正是 `Bearer {token}` → 对 OpenList 必挂。
- 原版只支持“填一个令牌”；无用户名密码换 JWT、无 hash 登录、无分页、无签名。
- 直链用字符串替换 `/dav` 再拼 `/d/`（`main.py:214`），路径含 `/dav` 会误伤，中文未统一编码。

---

## 3. SmartStrm 实测结论（CDP，192.168.50.15:8024）

- 版本 v0.5.1 免费版；后端 Werkzeug 3.1.9 / Python 3.13；前端 Vue 3 global build + axios + Bootstrap 5 + hash 路由；接口 `/api/storages`、`/api/tasks`、`/api/tasks/{name}/log`、`/api/storage/{name}/browse?path=`、`/api/storage/{name}/test`、`/api/settings`、`/api/plugins`、`/api/drivers/available`、`/api/version`、`/api/license`。
- 导航：任务管理 / 存储管理 / 存储浏览 / 插件管理 / 系统设置；左下免费版 + 版本号 + 退出。
- **任务列表**：任务名、存储、路径、定时、下次运行、操作（运行 / 编辑 / 日志 / 删除）；顶部“运行所有 / 添加任务”。
- **任务日志是 Bootstrap Modal 弹窗**（深色 `<pre>`，自动滚动）—— 这正是“窗口弹出”的实锤；本重写改为内嵌面板。
- **存储**：驱动含 OpenList/AList、WebDAV、本地文件系统、夸克、夸克TV、115开放平台、天翼、ANi Open、迅雷、123开发者、123第三方、光鸭、移动云盘；OpenList 字段 = 地址 / Token / 强制刷新目录 / 替换 STRM 地址。
- **任务**：名称（唯一，改已有=复制新建）、存储、扫描路径（可点 ↑ 选目录）、Crontab（5 段，空=不定时，带选择器/清除）、目录时间检查、增量/同步生成（同步可保留本地刮削文件）、工具、插件；STRM 固定存 `/strm/{任务名}`。
- **工具**：STRM 内容替换、全量覆写、一键清除。
- **插件**：STRM内容替换 v0.1、自定义STRM文件名 v0.2、提取视频封面 v0.1(Pro)、非法文件名修正 v0.5、飞牛影视刷新 v0.3(Pro)、Infuse.ISO兼容 v0.3、高级扫描过滤 v0.1、文件名关键词过滤 v0.2、任务请求延时 v0.1；全局开关 + 任务级独立配置。
- **存储浏览**：存储下拉、路径栏、批量命名、影视识别、新建任务、新建目录、当前目录搜索；列：名称/大小/修改时间。
- **系统设置** Tab：STRM 设置 / 影视识别 / 302代理(Pro) / Webhook(Pro) / 关于。
  - STRM 设置：媒体后缀、大小阈值、复制文件后缀、生成根目录 `/strm`、基础地址、URL 编码、生成类型（文件编号/路径兼容）、启用签名 + 密钥、生成预览。
  - **关键设计**：STRM 内容写的是**它自己的解析地址** `http://ip:8024/smartstrm/{storage}/{path}?sign=...`，播放时由它 302 到网盘直链；不是直接写 OpenList `/d/`。这带来签名、302 代理、统一收口。
  - Webhook：带 token 的 URL；Emby 通知测试、Emby 删除同步、运行任务、QAS/CloudSaver/CloudDrive2/MoviePilot/油猴触发。
  - 302 代理：服务端口、媒体服务器地址、首播优化、外置播放器按钮、隐藏 Emby Premiere。

---

## 4. 新架构（已确认：FastAPI + Vue3 + Element Plus）

```
Vue3 SPA (Vite) ──/api/*──> FastAPI (uvicorn)
     │  SSE 日志               │
     │                         ├── TaskEngine (asyncio + APScheduler)
     │                         ├── Storage adapters: OpenList | WebDAV | Local
     │                         ├── Resolver /s/{storage}/{path}?sign=  → 302
     │                         └── SQLite (WAL) + logs/{task}/{run}.log
     └── /strm（生成目录，挂给 Emby）
```

### 4.1 技术选型
| 层 | 选择 | 理由 |
|----|------|------|
| Web | FastAPI + uvicorn | 原生 async、SSE、类型校验 |
| ORM/DB | SQLAlchemy 2.0 async + aiosqlite + Alembic | 每请求独立 session，WAL + busy_timeout |
| 调度 | APScheduler 3.x（进程内 cron） | 干掉系统 crontab 与 cron.bak，跨平台 |
| HTTP | httpx（async，连接池、超时、重试） | 替代 easywebdav / requests |
| 前端 | Vue 3 + Vite + TS + Element Plus + Pinia + vue-router | 组件全、表格/表单/抽屉现成 |
| 日志 | stdlib logging + RotatingFileHandler + ring buffer | SSE 从 ring/文件偏移续传 |
| 测试 | pytest + respx + 假 OpenList；vitest | 契约测试驱动适配层 |

### 4.2 目录结构
```
alist-strm/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                 # FastAPI 入口、静态托管
│  │  ├─ api/ (tasks, storages, settings, plugins, logs, webhook, resolver)
│  │  ├─ core/ (config, security, logging, sse)
│  │  ├─ models/ (ORM)
│  │  ├─ schemas/ (Pydantic)
│  │  ├─ engines/ (task_engine, diff, scan, strm_writer)
│  │  ├─ storages/ (base, openlist, webdav, local)
│  │  └─ plugins/ (content_replace, keyword_filter, custom_name, delay, scan_filter, illegal_name)
│  ├─ migrations/ (Alembic)
│  └─ tests/
├─ frontend/
│  ├─ src/ (views: Tasks, Storages, Browser, Plugins, Settings; components: LogDrawer)
│  ├─ vite.config.ts
│  └─ package.json
├─ scripts/migrate_v6.py        # 导入旧 config.db
├─ docker/ (Dockerfile, compose.yml)
├─ PLAN.md
└─ README.md
```

### 4.3 数据模型（核心表）
- `storage(id, name UNIQUE, driver, config_json, enabled, created_at)`
- `task(id, name UNIQUE, storage_id, remote_path, local_name, cron, enabled, mode[incremental|sync], mtime_check, keep_nfo, refresh_before_scan, delay_min, delay_max, plugin_json, last_run_id, next_run_at)`
  - `name` 只是任务标识；`local_name` 是**独立可配的输出目录**（相对生成根目录，支持多级，如 `剧集/动漫`；留空回退任务名；禁止绝对路径 / `..`；同目录不允许被多个任务占用）。
- `task_run(id, task_id, status[pending|running|success|failed|canceled], started_at, finished_at, stats_json, error)`
- `dir_cache(id, task_id, remote_path, mtime, etag, updated_at)` —— 目录级增量，替代整棵 JSON
- `setting(key PRIMARY KEY, value)`
- `user(id, username UNIQUE, password_hash, created_at)`
- `plugin(id, key, enabled, config_json, scope[global|task], task_id nullable)`
- `schema_version(version)` —— Alembic 管理

### 4.4 任务引擎（解决“慢”的核心）
1. **进程内 async**，不 `subprocess`：单任务串行执行，全局并发默认 2（可配），同任务重复触发返回同一 run。
2. **限速按请求**：只在 `fs/list` / `fs/get` 等远程调用之间做随机延时（`delay_min~max`），本地写盘不 sleep。
3. **目录级 mtime 跳过**：远端 mtime 未变则整棵子树跳过；同步模式比对本地并删除远端已不存在的 strm，按规则保留刮削文件。
4. **流式写盘**：按目录批量生成，避免把整棵树放内存；大目录分页 `/api/fs/list`（`page/per_page`）。
5. **状态机 + 取消 + 超时**：`pending → running → success/failed/canceled`；每次 run 有独立日志文件与统计（新增/跳过/删除/失败数）。
6. **失败重试与退避**：429/5xx 指数退避；401 自动重登（有账号密码时）。

### 4.5 日志（解决“弹窗”）
- 后端：`logs/{task}/{run_id}.log`，`RotatingFileHandler`；内存 ring buffer 2000 行；SSE `GET /api/tasks/{id}/logs/stream?run_id=&after=offset`，断线用 offset 续传。
- 前端：任务详情页右侧 **Element Plus Drawer 内嵌日志**（不是 Modal、不跳页），支持暂停/自动滚动/级别过滤/搜索/下载；运行中实时追加。
- 日志页首屏 O(1)：只读尾部 N 行 + 偏移，不再 `readlines()` 全量。

### 4.6 OpenList 适配层（解决“令牌/API”）
| 能力 | 实现 |
|------|------|
| 鉴权 | ① 管理令牌：`Authorization: <token>`（原样，无 Bearer）② 用户名+密码：`POST /api/auth/login` 取 JWT ③ hash 登录（可选） |
| 列表 | `POST /api/fs/list` `{path, password, page, per_page, refresh}`；`refresh` 仅在任务开关「生成前刷新」开启时 true |
| 直链 | `POST /api/fs/get` 取 `raw_url`、`sign`；带签名/过期；失败回退 `/d/{path}` |
| 兼容 | 同时兼容 AList v3（同 API 族），启动探测 `/api/me` 或 `/api/public/settings` |
| WebDAV | httpx PROPFIND，替代 easywebdav；作为兜底驱动 |
| 风控 | 请求级随机延时、并发上限、429 退避、批量目录分页 |

### 4.7 STRM 生成与解析（学 SmartStrm 的关键设计）
- 两种内容模式（设置项）：
  1. **解析模式（默认）**：写入 `{base_url}/s/{storage}/{urlencoded_path}?sign={hmac}`；播放时 `Resolver` 调 OpenList 取直链并 302，支持 Range/HEAD。好处：换域名只改 base_url、可签名防猜、可接 302 代理。
  2. **直链模式**：写入 OpenList `/d/{path}`，兼容旧行为。
- `sign`：HMAC-SHA256(path, secret)，密钥可在设置中重置；内网 IP + 302 代理时可选免签。
- URL 编码开关（默认开），避免中文/特殊字符兼容问题。

### 4.8 API 设计（对齐 SmartStrm 的直觉）
```
GET/POST   /api/storages                 # 列表/新增
PUT/DELETE /api/storages/{id}
POST       /api/storages/{id}/test       # 连通性
GET        /api/storages/{id}/browse?path=
GET/POST   /api/tasks
PUT/DELETE /api/tasks/{id}
POST       /api/tasks/{id}/run
POST       /api/tasks/{id}/cancel
GET        /api/tasks/{id}/runs
GET        /api/tasks/{id}/logs?run_id=&after=&limit=
GET        /api/tasks/{id}/logs/stream   # SSE
GET/PUT    /api/settings
GET        /api/plugins ; PUT /api/plugins/{key}
POST       /api/webhook/{token}          # QAS/CloudSaver/Emby
GET        /s/{storage}/{path}           # STRM 解析 + 302
GET        /api/health ; GET /api/version
```

### 4.9.0 任务名与输出目录解耦（已实现）

- **任务名称**：唯一标识，仅用于展示/引用，不再决定落盘位置。
- **输出目录**：任务编辑页单独字段，**不锁定前缀**：可填相对路径（挂到生成根目录下）或绝对路径（按填写值直接使用）；留空时回退为任务名。
- 校验：禁止 `..`、控制字符与 Windows 非法字符；不同任务不允许落到同一输出目录（按解析后的绝对路径比较，409）。
- 预览：编辑页顶部横幅实时显示最终路径（`生成根目录/输出目录`）。

### 4.9.1 「生成前刷新」开关（新增需求）

- **位置**：任务/配置编辑页「执行选项」区，与「目录时间检查」「增量/同步生成」同一组，一个 Switch：**生成前刷新 OpenList 目录**，**默认关**。
- **语义**：
  - **关**（默认）：任务运行与目录遍历全部吃 OpenList 自身缓存，不做任何强制刷新。
  - **开**：本次 run 内每次列目录 `/api/fs/list` 都带 `refresh: true`，强制从网盘取最新列表——等价原版 README 里的“启用 alist 强制刷新”，但改为**任务级、显式、默认关**。
- **适用范围**：仅对支持 refresh 的驱动生效（OpenList / AList）；WebDAV、本地驱动忽略并在 UI 上置灰说明。
- **代价提示**：开关下方小字“遍历到的每个目录都会发起网盘刷新请求，目录多时耗时与风控风险上升”，不做二次弹窗。
- **日志**：run 开始时记录 `refresh_before_scan=true`；逐目录刷新用 DEBUG 级别，避免日志爆炸。
- **数据**：`task.refresh_before_scan BOOLEAN DEFAULT 0`。
- **路径规则**：OpenList API 使用逻辑路径（去掉 `/dav` 前缀）；`/dav/` 只在 WebDAV 模式使用。
- **原版对照（只记录，不改旧代码）**：原版 README 的“启用 alist 强制刷新”即此开关；原版实现是每轮无条件刷新根目录（`main.py:353`）且带 `Bearer` 鉴权 bug，重写版一并修正。
- **不做进一期**：“只刷新任务根路径一次”的轻量模式（后续可作为开关旁的高级选项）。

### 4.9.2 插件体系扩展：解析层钩子（「首播优化」已移交 MediaWarp）

> 决定：**首播优化 / 302 交给 MediaWarp**，本项目不实现 `prewarm` 插件；下面只保留插件钩子设计，供以后扩展。

- **为什么不能做成生成插件**：首播慢发生在**播放/探测请求**到达解析服务时，生成阶段已经结束；因此插件体系要分三类钩子：
  | 类型 | 时机 | 例子 |
  |------|------|------|
  | `scan` | 遍历/过滤时 | 关键词过滤、高级扫描过滤、非法文件名修正 |
  | `generate` | 写 .strm 前后 | 内容替换、自定义文件名、自定义后缀 |
  | `resolve` | 播放请求到达 `/s/...` 时 | **首播优化（prewarm）**、自定义响应头、探测代答 |
- **（已移交）首播优化插件 `prewarm`**：不在本项目实现，由 MediaWarp 的 AlistStrm 302 + 预提取负责。
  - 触发：解析请求为探测型（`HEAD`，或 `Range: bytes=0-*`，或 UA 命中 ffprobe/Emby/Jellyfin/Infuse）。
  - 动作：① 异步向上游直链发 `Range: bytes=0-{probe_bytes}` 热身（预热 CDN/连接/DNS）；② 可选“探测代答”：由解析服务直接代理前 N 字节（默认 1–4 MB）返回 206，让媒体服务器立刻拿到编码信息；③ 普通播放请求仍 302。
  - 配置：`enabled`、`probe_bytes`、`warm_wait_ms`（0=不等待）、`proxy_probe`（true/false）、`ua_patterns`。
  - 安全边界：单请求字节上限、上游超时、失败**立即回退 302**、每路径并发上限、命中率/耗时打点（TTFB p50/p95）。
  - 代价：`proxy_probe=true` 时探测流量会经过本服务；仅对探测请求生效，不参与正式播放。
- **插件清单**：内置插件用注册表（`@plugin(hook=...)`）+ Pydantic 配置 schema；外部插件只从受信目录加载，不执行任意 pip 安装代码。
- **作用域**：全局默认 + 存储级/任务级覆盖（与 SmartStrm 的“全局/任务级插件”一致）。
- **与 MediaWarp 的关系**：MediaWarp 负责播放链路（302、首播、预提取）；本项目只负责生成与解析地址，**不重复实现**。
- **验收（移交后不再适用）**：由 MediaWarp 侧验证。

### 4.9 UI 页面（Element Plus）
- **任务**：表格（名称/存储/路径/定时/下次运行/状态/操作）、运行/编辑/日志/删除、运行所有、添加任务；编辑用 Drawer（不用弹窗打断）。
- **存储**：表格 + 添加/编辑/测试/删除；驱动选择动态表单。
- **浏览**：存储下拉、面包屑路径、批量命名、新建任务、新建目录、搜索；右键菜单（重命名/移动/删除/复制 STRM）。
- **插件**：卡片网格（全局开关 + 任务级覆盖）。
- **设置**：STRM / 302 代理(可选) / Webhook / 关于；带生成预览。
- **任务详情**：顶部统计 + 运行历史 + **内嵌实时日志面板**（SSE）。
- 深色模式、响应式；登录页 + 首启引导建号。

### 4.11.1 配置持久化：DB 为主 + config.yaml 镜像

参考 SmartStrm 用 `config.yaml` 保存配置的习惯，但避免“手改文件 vs 数据库”双写冲突：

- **SQLite 是唯一事实来源**（任务/存储/设置/插件）。
- 每次写操作后异步导出 `{data_dir}/config.yaml` 作为人类可读镜像（权限 0600，密钥字段保留但单独存放）。
- 提供 `/api/settings/export` 与 `/api/settings/import`；DB 为空且存在 `config.yaml` 时首次启动自动导入。
- 导入只做“合并/覆盖”二选一，并记录 schema 版本，避免旧字段串味。

### 4.10 安全
- bcrypt/argon2 密码；Secure/HttpOnly Cookie + CSRF；关闭公开 register；首启 setup token。
- `secret_key` 从 env/首启生成，不入库不入镜像。
- 日志渲染不 `|safe` 原始 HTML；前端用文本节点。
- 解析器校验 `sign` 与路径穿越；`/s/` 不暴露存储凭证。
- 更新检查改为“点击才检查”，不做启动自动覆盖。

### 4.11 迁移与兼容
- `scripts/migrate_v6.py`：只读旧 `/config/config.db`，导入 `config`、`user_config`；旧 `download_interval_range` → `delay_min/max`；旧 `update_mode` → `mode`。
- 旧 `cache/webdav_directory_cache_*.json` 不导入（新表替代）。
- 已生成的 .strm 保持不变；提供“STRM 内容替换”工具批量改 base_url。
- 旧密码（werkzeug hash）可校验，登录时升级为 bcrypt。

---

## 5. 里程碑

| 阶段 | 内容 | 人日 | 验收标准 |
|------|------|------|----------|
| M0 基建 | 目录重构、FastAPI 骨架、DB/Alembic、登录/首启、Docker 开发环境、前端壳 | 1.5 | `docker compose up` 可登录进入空壳；`pnpm build` 通过 |
| M1 引擎 | OpenList/WebDAV/Local 适配、任务引擎、增量/同步、mtime 跳过、请求限速、目录缓存、「生成前刷新」开关 | 3.2 | 开关关=纯缓存、开=逐目录 refresh；对真实 OpenList 跑通 1 万文件；重复点击不重复跑 |
| M2 UI | 任务/存储/设置/插件页 + SSE 日志面板 + 任务编辑里的「生成前刷新」开关 | 3.5 | 日志首屏 <300ms、实时追加、可取消；开关默认关、带风控提示 |
| M3 校验工具 | 失效 STRM 快扫/慢扫（HEAD + timeout + 并发上限）、一键清理、域名替换、浏览页 | 2 | 1 万 strm 校验不挂死、可取消、有进度 |
| M4 插件/Webhook | 内容替换、关键词过滤、自定义名、非法文件名、延时、扫描区间；Emby 删除同步 + QAS/CS 触发 | 2.5 | 全局/任务级插件生效；webhook token 校验 |
| M5 迁移发布 | 旧库迁移、文档、测试、镜像、Compose | 2 | 老配置无损导入；旧 strm 不动；镜像可跑 |

合计约 **14 人日**（不含二期）。

**硬性指标**：无 `subprocess`；无 `database is locked`；日志 O(1) 打开；任务并发可控；Linux/Windows 一致（不依赖 crontab）。

## 6. 测试计划
- 单元：路径映射/URL 编码/sign 校验/cron 解析/增量 diff/文件大小与后缀过滤。
- 契约：`respx` mock OpenList `/api/fs/list`、`/api/fs/get`、401 重登、429 退避、分页。
- 集成：假 OpenList + 临时目录，跑 1000 文件，断言生成的 strm 数量/内容/删除行为。
- 迁移：构造 v6 旧库，断言导入字段。
- 前端：`pnpm build`（含 tsc）+ vitest 关键 store；可选 Playwright 冒烟（登录→建存储→建任务→看日志）。
- 手工：用主人的真实 OpenList 做一次全量 + 一次同步删除（需确认后再执行）。

## 7. 部署
- 多阶段 Docker：`node:22` 构建前端 → `python:3.13-slim` 运行；非 root。
- 卷：`/config`（DB/配置）、`/strm`（生成目录）、`/logs`（可选）。
- 环境变量：`PORT`、`ADMIN_USERNAME`、`ADMIN_PASSWORD`、`SECRET_KEY`、`TZ`。
- 健康检查 `/api/health`；Compose 示例与旧版端口（5000/8024）分离，避免冲突。

## 8. 风险与对策
| 风险 | 对策 |
|------|------|
| OpenList 版本字段差异 | 适配层 + 契约测试 + 真实实例联调；启动探测版本 |
| 网盘风控 429 | 请求级限速、并发上限、指数退避；不按文件 sleep |
| 重写期数据/旧 strm | 只读迁移、保留 main 分支、双跑对比、提供回滚 |
| UI 工作量 | Element Plus + 复用组件；一期砍掉 TMDB/302/多驱动 |
| AGPL 合规 | 保留 LICENSE、源码开源；不引入闭源代码 |

## 9. 二期候选（本期不做）
- 多网盘驱动（夸克/115/天翼/123/迅雷/光鸭/移动）与扫码登录。
- TMDB 智能识别 + 批量命名模板。
- 提取视频封面（ffmpeg / 云盘缩略图）。
- 302 代理服务器（端口、首播优化、外置播放器按钮）。
- CloudDrive2 / MoviePilot / 油猴触发。
- 本地文件系统实时监听（inotify/watchdog）。

## 10. 待确认
1. **MVP 边界**：只做 M0–M3（核心生成 + UI + 日志 + 校验），还是 M4/M5 一起做？
2. **302 代理 / 签名**：默认为“解析模式 + 签名”，是否一期就要 302 代理服务？
3. **部署目标**：仅 Docker/Linux，还是也要 Windows 直接跑？（影响路径与打包）
4. **旧数据**：现在是否有需要保留的旧 `/config/config.db` 和生成目录？迁移脚本要不要现场跑一次？

## 11. 下一步
1. 主人确认 §10。
2. `git switch -c rewrite`，按 M0 搭骨架（不动 main）。
3. 先做 OpenList 适配层 + 任务引擎，用真实 OpenList 只读联调（不跑任务、不写远端）。
4. 再上 UI 与 SSE 日志。
