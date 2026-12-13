# Changelog

## v0.3.1（2026-12-13）

- 修复任务日志重复显示：抽屉先拉历史、SSE 又从头回放，导致整段日志出现两次。
- SSE 改为按字节 offset 续传，并支持 `Last-Event-ID`，断线重连不会重复或漏行。
- 日志流改为轮询文件增量，保留实时性且不再依赖内存队列回放。

## v0.3.0（2026-12-13）

- 新增「仅新增」任务模式：所有已存在的 `.strm` 与刮削副本完全不碰，只生成缺失文件。
- 任务模式改为三选一：增量（内容变化会更新）/ 仅新增（只补缺）/ 同步（删除远端已不存在的 STRM）。
- 增量模式不需要先跑一次全量：首次运行会遍历并比对，已有文件保留，只是没有目录缓存所以不会跳过目录。

## v0.2.9（2026-12-13）

- 任务日志上限：每次运行结束后只保留最后 N 行（默认 1000，0 = 不限制）。
- 启动清理：删除超过 N 天的任务日志与 `app.log.*` 轮转备份（默认 7 天，0 = 不按天清理）。
- 设置页新增「日志」标签，可调整最大行数与保留天数，配置同步写入 config.yaml。

## v0.2.8（2026-12-12）

- 新任务默认请求间隔改为 0（不限速）；已有任务保持原值，可在任务编辑里改成 0。
- 任务结束日志新增一行：「本次生成 X 个 STRM，跳过 Y 个，复制 Z 个」。
- 任务编辑的间隔提示说明：0 最快；大于 0 会在列目录/下载复制文件后等待。

## v0.2.7（2026-12-12）

- 修复任务列表 `last_run_status` 永远为 null：运行状态现在会从 pending/running 正确变为 success/failed/canceled。
- 任务列表改为常驻 3 秒轮询（静默刷新），并支持窗口重新聚焦时刷新。
- 任务结束状态更新增加重试，避免 SQLite 锁导致状态卡在 running。
- Docker CLI：显式传入的 `PUID`/`PGID`/镜像等参数不再被 `cli.env` 覆盖。
- 容器入口支持 `AS_CHOWN_DIRS`，可为 `/strm` 之外的任务输出目录批量 chown。

## v0.2.6（2026-12-12）

- 登录加速：bcrypt cost 默认从 12 降到 10，接口耗时约 0.32s → 0.085s。
- 已存在的高 cost / 旧 Werkzeug 哈希在登录成功时自动重哈希为当前 cost。
- 新增 `AS_BCRYPT_ROUNDS`（默认 10，范围 4~15）。

## v0.2.5（2026-12-12）

- config.yaml 升级为配置来源：应用启动时按 YAML 加载存储/任务/插件/设置（按名称 upsert，未再删除的条目才清理）。
- 设置页「备份/恢复」新增「重新加载 config.yaml」，修改文件后无需重启。
- 修复设置页保存时报「生成根目录由部署环境决定」的问题（只读项不再提交）。
- 允许 POST 未修改的 strm_root，修改为其它值仍拒绝。

## v0.2.4（2026-12-12）

- 修复设置页保存时误把只读的「生成根目录」一起提交、导致整页保存失败的问题。
- 后端允许提交未修改的 strm_root，修改为其它值仍会被拒绝。

## v0.2.3（2026-12-12）

- 新增「保留远端修改时间」（默认开启）：生成的 .strm 与复制的 nfo/jpg/字幕使用 OpenList/WebDAV 返回的 modified 作为本地 mtime。
- 设置页可关闭该行为；已存在的文件也会被校正 mtime。

## v0.2.2（2026-12-12）

- 默认运行用户改回与原版一致：root（不再要求宿主机目录可 chown）。
- 仍支持 `PUID`/`PGID` 切换非 root；入口会先测试写入，失败时自动回退 root 并给出明确提示。
- docker compose 默认镜像改为 GHCR 发布镜像，并透传 PUID/PGID。

## v0.2.1（2026-12-12）

- 修复容器以 uid 1000 运行、宿主机 `/config` 为 root 时无法写 `secret.key`/数据库的问题。
- 新增容器入口：启动时按 `PUID`/`PGID`（默认 1000）修正 `/config`、`/strm`、`/logs` 属主，再降权运行。
- 新增 `docker/alist-strm` CLI：install/start/stop/restart/status/logs/update/uninstall。

## v0.2.0（2026-12-12）

重写版首个发布：FastAPI + Vue 3，替代原 Flask + jQuery 版本。

### 后端

- OpenList / AList v3 适配：令牌或账号密码登录、分页、强制刷新、`raw_url`/签名直链、超时与重试。
- WebDAV（httpx PROPFIND）与本地文件系统适配。
- 进程内任务引擎：增量/同步、目录 mtime 跳过、请求级随机延时、元数据复制、同步清理（含 `keep_nfo` 语义）。
- APScheduler 定时任务、签名解析 `/s/...` 302、运行历史与实时 SSE 日志。
- 插件执行：内容替换、自定义文件名、非法文件名、关键词过滤、扫描过滤、请求延时、Infuse ISO。
- Webhook：QAS / CloudSaver / Emby 删除通知；触发记录可查。
- 系统日志、系统信息、失效 STRM 校验/清理/域名替换、config.yaml 导出导入、旧库迁移脚本。

### 前端

- Vue 3 + Vite + TypeScript strict + Element Plus，SmartStrm 风格布局与暗色模式。
- 任务/存储启用开关、搜索与批量操作、路径选择器、克隆、全量覆写、一键清除。
- 运行历史弹窗、单次日志、任务日志弹窗、系统日志页、移动端侧栏。
- 存储浏览文件操作、批量命名、分页、预览/复制直链/下载、从目录建任务。
- 插件管理全局表单 + 任务级覆盖。

### 部署

```bash
docker run -d --name alist-strm \
  -p 5000:5000 \
  -v /path/config:/config \
  -v /path/strm:/strm \
  -e AS_ADMIN_USERNAME=admin \
  -e AS_ADMIN_PASSWORD=change-me \
  ghcr.io/767939287/alist-strm:v0.2.0
```

镜像同时推送 `latest` 标签；Web 静态包见 Release 附件。
