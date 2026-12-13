# 开发说明（重写版）

本仓库 `main` 为全新重写版（FastAPI + Vue 3），原 Flask 版本保留在 `backup` 分支可随时对照。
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

### Docker CLI（推荐）

```bash
curl -fsSL https://raw.githubusercontent.com/767939287/alist-strm/main/docker/alist-strm -o /usr/local/bin/alist-strm
chmod +x /usr/local/bin/alist-strm

PORT=5000 \
ADMIN_USERNAME=admin ADMIN_PASSWORD=change-me \
alist-strm install

alist-strm status
alist-strm logs
alist-strm update
alist-strm uninstall --purge
```

数据默认在 `$PWD/alist-strm/{config,strm,logs}`，参数会写入 `config/cli.env`。
默认容器内以 **root** 运行（与原版一致），root 所属的挂载目录可直接写。
如果需要非 root，传 `PUID=1000 PGID=1000`，入口会先 `chown` 并测试写入；挂载不支持 chown 时会自动回退 root。

### docker compose

```bash
docker compose -f docker/docker-compose.yml up -d --build
# 访问 http://<host>:5088
```

卷：`data -> /config`、`strm -> /strm`、`logs -> /logs`。

> 根目录的旧 `Dockerfile` 属于原版 Flask 应用；重写版请使用 `docker/Dockerfile`（compose 已指向它）。

## 已知未做

- TMDB 影视识别、i18n、本地文件实时监听、全局命令搜索：需要外部服务或较大改动，暂未实现。

## 当前进度（M0）

- [x] 登录 / 首启引导 / 会话
- [x] 存储、任务 CRUD（驱动连接与任务引擎为 M1）
- [x] 任务名与输出目录解耦（输出目录可相对/绝对、不锁前缀，带路径校验）
- [x] 插件开关、STRM 设置
- [x] SmartStrm 风格布局（侧栏 + 浅灰底 + 卡片 + 表格）
- [x] 暗色模式（跟随系统 + 手动切换，侧栏/登录页可切换）
- [x] M1 OpenList / WebDAV / 本地适配层、任务引擎、APScheduler、签名解析
- [x] M2 任务状态/运行/取消、抽屉式实时日志、真实目录浏览
- [x] M3 失效 STRM 校验、清理、批量域名替换
- [x] M4 插件执行（内容替换/关键词过滤/自定义名/非法名/扫描过滤/延时/ISO，**全局 UI + 任务级覆盖**）、Webhook
- [x] M5 旧库迁移脚本、config.yaml 镜像/导入导出

## 使用要点

- OpenList 令牌：后台「设置 → 其他 → 令牌」，填写后原样放入 `Authorization`（不要加 Bearer）。
- 每个任务的「生成前刷新 OpenList 目录」默认关；开启后会对遍历到的每个目录发 `refresh=true`。
- 同步模式 + 关闭「保留本地刮削的文件」时，会连带删除失效 STRM 对应的 nfo/图片/字幕（含 -thumb/-poster/-fanart 变体）；开启时只删 .strm。
- STRM 内容：配置了「基础地址」且开启签名时写入 `{base}/s/{storage}/{path}?sign=...`，播放时 302；否则写存储直链。
- 任务模式：增量（保留已有、内容变化更新）/ 仅新增（已有文件完全不碰、只补缺）/ 同步（清理远端已不存在的 STRM）。
- 日志：任务日志默认保留 1000 行，启动时清理 7 天前的任务日志与 app.log 轮转备份（设置页「日志」可改）。
- 默认保留远端修改时间：STRM/复制文件 mtime = OpenList 的 modified（设置页可关）。
- 输出目录可填相对路径（挂到生成根目录）或绝对路径。
- 实时日志：任务操作列的文档图标打开弹窗（SmartStrm 式深色控制台）；SSE 断线会自动重连。
- 系统日志：左侧「系统日志」查看 app.log，2s 自动刷新、级别/关键词过滤、历史文件选择/删除、下载与复制。
- 任务：启用开关、搜索、批量启用/停用/删除、运行历史（单次日志/下载）、路径选择器、克隆、全量覆写、一键清除、忽略目录、复制开关。
- 存储：启用开关、OpenList 令牌/账号密码双模式、raw_url/SSL/分页高级项、WebDAV 凭据嵌入/SSL、测试详情与耗时。
- 浏览：新建目录、重命名/移动/删除、复制直链/下载/预览、从此处建任务、批量命名、分页。
- 设置：备份/恢复（config.yaml 导出导入）、系统信息、签名轮换、Webhook 触发记录、检查更新、修改密码/忘记密码、主题跟随系统。
- 任务完成/失败会在页面右下角弹通知；移动端侧栏可折叠。
- 失效校验/域名替换：任务操作列的扳手图标。
- 插件：「插件管理」全局配置 7 个插件；任务编辑页「任务插件」可逐项覆盖（不勾选覆盖=用全局）。
- Webhook：「系统设置 → Webhook」复制地址；支持 `{"task":"tv"}`、`{"strmtask":"tv,movie"}`、Emby 删除事件（仅清理本地 .strm）。
- 配置：`{data_dir}/config.yaml` 是配置来源（0600）。启动时按 YAML 加载存储/任务/插件/设置；UI 写操作会同步回 YAML；改完文件可在「设置 → 备份/恢复 → 重新加载 config.yaml」生效，无需重启。
- 也可 `GET /api/config/export` 下载、`POST /api/config/import` 导入。用户、运行历史、目录缓存仍在 SQLite。
- 旧库迁移：先启动新版一次完成建表，再执行
  `python scripts/migrate_v6.py --old-db /config/config.db --data-dir backend/data`；
  旧 Werkzeug 密码哈希仍可登录，登录后自动升级为 bcrypt。
