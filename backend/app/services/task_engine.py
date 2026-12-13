"""Task execution engine.

Single asyncio process, no subprocesses: duplicate clicks share one run,
remote calls respect the per-task delay, local writes never sleep.
"""

from __future__ import annotations

import asyncio
import fnmatch
import logging
import os
import random
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import delete, select

from app.api.settings import load_settings
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.signing import canonical_path, get_sign_secret, sign_path
from app.models import DirCache, Plugin, Storage, Task, TaskRun
from app.services.run_logger import RunLogger
from app.storages import Entry, StorageAdapter, StorageError, build_storage

logger = logging.getLogger(__name__)


class TaskBusyError(RuntimeError):
    def __init__(self, task_id: int):
        super().__init__(f"任务 {task_id} 正在运行")
        self.task_id = task_id


class TaskNotFoundError(RuntimeError):
    pass


def _safe_segment(name: str) -> str | None:
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        return None
    if any(ord(ch) < 32 for ch in name):
        return None
    return name


def _extensions(value: object) -> set[str]:
    return {item.strip().lower().lstrip(".") for item in str(value or "").split(",") if item.strip()}


def _sanitise_filename(name: str, max_bytes: int = 230) -> str:
    cleaned = "".join("_" if ch in '\\/:*?"<>|' or ord(ch) < 32 else ch for ch in name).strip()
    cleaned = cleaned.rstrip(". ")
    if not cleaned:
        cleaned = "unnamed"
    encoded = cleaned.encode("utf-8")
    if len(encoded) > max_bytes:
        suffix = Path(cleaned).suffix
        stem = Path(cleaned).stem
        while len((stem + suffix).encode("utf-8")) > max_bytes and stem:
            stem = stem[:-1]
        cleaned = stem + suffix
    return cleaned


class TaskEngine:
    def __init__(self) -> None:
        self._running: dict[int, asyncio.Task] = {}
        self._semaphore: asyncio.Semaphore | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def _sem(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._loop is not loop or self._semaphore is None:
            self._loop = loop
            self._semaphore = asyncio.Semaphore(max(1, int(settings.max_concurrent_runs)))
        return self._semaphore

    def is_running(self, task_id: int) -> bool:
        handle = self._running.get(task_id)
        return bool(handle and not handle.done())

    async def recover_stale_runs(self) -> None:
        async with SessionLocal() as db:
            runs = (
                await db.scalars(select(TaskRun).where(TaskRun.status.in_(("pending", "running"))))
            ).all()
            for run in runs:
                run.status = "failed"
                run.error = "服务重启，运行中断"
                run.finished_at = datetime.utcnow()
            await db.commit()
            if runs:
                logger.info("已把 %s 个中断的运行标记为失败", len(runs))

    async def start_run(
        self,
        task_id: int,
        trigger: str = "manual",
        options: dict | None = None,
    ) -> int:
        if self.is_running(task_id):
            raise TaskBusyError(task_id)

        async with SessionLocal() as db:
            task = await db.get(Task, task_id)
            if task is None:
                raise TaskNotFoundError(f"任务 {task_id} 不存在")
            run = TaskRun(
                task_id=task_id,
                status="pending",
                stats_json={"trigger": trigger, "options": options or {}},
            )
            db.add(run)
            await db.commit()
            await db.refresh(run)
            run_id = run.id
            task.last_run_id = run_id
            await db.commit()

        handle = asyncio.get_running_loop().create_task(
            self._execute(run_id, task_id, trigger, options or {})
        )
        self._running[task_id] = handle
        handle.add_done_callback(lambda _future, tid=task_id: self._running.pop(tid, None))
        return run_id

    async def cancel(self, task_id: int) -> bool:
        handle = self._running.get(task_id)
        if handle is None or handle.done():
            return False
        handle.cancel()
        try:
            await handle
        except asyncio.CancelledError:
            pass
        return True

    async def shutdown(self) -> None:
        handles = [handle for handle in self._running.values() if not handle.done()]
        for handle in handles:
            handle.cancel()
        if handles:
            await asyncio.gather(*handles, return_exceptions=True)
        self._running.clear()
        self._semaphore = None
        self._loop = None

    async def _finish_run(
        self,
        run_id: int,
        status: str,
        stats: dict | None = None,
        error: str | None = None,
    ) -> None:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                async with SessionLocal() as db:
                    run = await db.get(TaskRun, run_id)
                    if run is None:
                        return
                    run.status = status
                    run.finished_at = datetime.utcnow()
                    if stats is not None:
                        run.stats_json = stats
                    if error:
                        run.error = error[:2000]
                    await db.commit()
                    return
            except Exception as exc:  # noqa: BLE001 - retry SQLite lock contention
                last_error = exc
                await asyncio.sleep(0.2 * (attempt + 1))
        logger.error("更新任务运行状态失败 run=%s: %s", run_id, last_error)

    async def _execute(self, run_id: int, task_id: int, trigger: str, options: dict) -> None:
        async with self._sem():
            run_log = RunLogger(task_id, run_id)
            stored: dict = {}
            try:
                async with SessionLocal() as db:
                    task = await db.get(Task, task_id)
                    if task is None:
                        raise TaskNotFoundError(f"任务 {task_id} 不存在")
                    storage = await db.get(Storage, task.storage_id)
                    if storage is None:
                        raise StorageError("任务关联的存储已被删除")
                    stored = await load_settings(db)
                    plugins = await self._load_plugins(db, task)
                    secret = None
                    if stored.get("sign_enabled") and stored.get("base_url"):
                        secret = await get_sign_secret(db)
                    run = await db.get(TaskRun, run_id)
                    if run is not None:
                        run.status = "running"
                        run.started_at = datetime.utcnow()
                        await db.commit()

                run_log.info(f"开始任务: {task.name}（触发: {trigger}）")
                run_log.info(f"存储: {storage.name} ({storage.driver}) 远程路径: {task.remote_path}")
                mode_label = {"incremental": "增量", "append": "仅新增", "sync": "同步"}.get(task.mode, task.mode)
                run_log.info(f"模式: {mode_label} | 目录时间检查: {task.mtime_check}")
                if task.refresh_before_scan:
                    run_log.info("生成前刷新: 开启（每个目录都会强制刷新）")

                adapter = build_storage(storage)
                async with adapter:
                    stats = await self._scan(
                        task, storage, adapter, stored, plugins, secret, run_log, options
                    )

                await self._finish_run(run_id, "success", stats)
                run_log.info(
                    "任务完成: 目录 {dirs_listed}，视频 {video_files}，新建 {strm_created}，"
                    "跳过 {strm_unchanged}，复制 {copied}，删除 {deleted}".format(**stats)
                )
                run_log.info(
                    f"本次生成 {stats['strm_created']} 个 STRM，"
                    f"跳过 {stats['strm_unchanged']} 个，复制 {stats['copied']} 个"
                )
            except asyncio.CancelledError:
                await self._finish_run(run_id, "canceled", error="用户取消")
                run_log.warning("任务已取消")
                raise
            except Exception as exc:  # noqa: BLE001 - surfaced to the UI
                try:
                    await self._finish_run(run_id, "failed", error=str(exc))
                except Exception:  # noqa: BLE001
                    logger.exception("标记任务失败状态时出错 run=%s", run_id)
                run_log.error(f"任务失败: {exc}")
                logger.exception("任务 %s 运行失败", task_id)
            finally:
                run_log.close()
                try:
                    run_log.trim(int(stored.get("task_log_max_lines", 1000)))
                except Exception:  # noqa: BLE001 - never fail a run on log cleanup
                    logger.exception("截断任务日志失败 task=%s run=%s", task_id, run_id)

    async def _scan(
        self,
        task: Task,
        storage: Storage,
        adapter: StorageAdapter,
        stored: dict,
        plugins: dict[str, dict],
        secret: str | None,
        run_log: RunLogger,
        options: dict,
    ) -> dict:
        output_root = self._output_root(task)
        output_root.mkdir(parents=True, exist_ok=True)
        run_log.info(f"输出目录: {output_root}")

        def plugin(key: str) -> dict:
            item = plugins.get(key) or {}
            return {"enabled": bool(item.get("enabled")), "config": dict(item.get("config") or {})}

        media_exts = _extensions(stored.get("media_extensions"))
        copy_exts = _extensions(stored.get("copy_extensions"))
        threshold = max(0, int(stored.get("size_threshold_mb") or 0)) * 1024 * 1024
        max_copy = max(0, int(stored.get("max_copy_mb") or 0)) * 1024 * 1024
        preserve_mtime = bool(stored.get("preserve_mtime", True))
        full_overwrite = bool(options.get("full_overwrite"))
        clear_output = bool(options.get("clear_output"))
        ignore_patterns = [
            item.strip().lower()
            for item in str(task.ignore_dirs or "").replace("\n", ",").split(",")
            if item.strip()
        ]

        def ignored(name: str) -> bool:
            lowered = name.lower()
            return any(fnmatch.fnmatch(lowered, pattern) for pattern in ignore_patterns)

        delay_min = task.delay_min
        delay_max = task.delay_max

        scan_filter = plugin("scan_filter")
        if scan_filter["enabled"]:
            cfg = scan_filter["config"]
            if cfg.get("media_extensions"):
                media_exts = _extensions(cfg["media_extensions"])
            if cfg.get("copy_extensions"):
                copy_exts = _extensions(cfg["copy_extensions"])
            if cfg.get("size_threshold_mb") is not None:
                threshold = max(0, int(cfg["size_threshold_mb"])) * 1024 * 1024

        delay_plugin = plugin("request_delay")
        if delay_plugin["enabled"]:
            cfg = delay_plugin["config"]
            delay_min = max(0, int(cfg.get("min", delay_min)))
            delay_max = max(delay_min, int(cfg.get("max", delay_max)))

        keyword_plugin = plugin("keyword_filter")
        keyword_cfg = keyword_plugin["config"] if keyword_plugin["enabled"] else {}
        keyword_list = [
            item.strip()
            for item in str(keyword_cfg.get("keywords") or "").replace("\n", ",").split(",")
            if item.strip()
        ]
        keyword_regex = bool(keyword_cfg.get("regex"))
        keyword_mode = str(keyword_cfg.get("mode") or "exclude")
        compiled = None
        if keyword_regex and keyword_list:
            import re

            try:
                compiled = re.compile("|".join(keyword_list))
            except re.error:
                compiled = None

        def keyword_blocked(name: str, is_dir: bool) -> bool:
            if not keyword_plugin["enabled"] or not keyword_list:
                return False
            if compiled is not None:
                matched = bool(compiled.search(name))
            else:
                matched = any(item.lower() in name.lower() for item in keyword_list)
            if keyword_mode == "include" and not is_dir:
                return not matched
            return matched

        illegal_plugin = plugin("illegal_name")["enabled"]
        illegal_truncate = max(32, int(plugin("illegal_name")["config"].get("truncate") or 230))
        iso_plugin = plugin("iso_compat")["enabled"]
        if iso_plugin:
            media_exts.add("iso")
        custom_plugin = plugin("custom_name")
        custom_template = str(custom_plugin["config"].get("template") or "{name}.strm") if custom_plugin["enabled"] else ""
        replace_plugin = plugin("content_replace")
        replace_find = str(replace_plugin["config"].get("find") or "") if replace_plugin["enabled"] else ""
        replace_with = str(replace_plugin["config"].get("replace") or "") if replace_plugin["enabled"] else ""

        def target_strm_name(name: str, extension: str) -> str:
            stem = Path(name).stem
            if iso_plugin and extension == "iso":
                return f"{stem}.iso.strm"
            if custom_template:
                candidate = custom_template.replace("{name}", stem).replace("{ext}", extension)
                if not candidate.lower().endswith(".strm"):
                    candidate += ".strm"
                return candidate
            return f"{stem}.strm"
        base_url = str(stored.get("base_url") or "").rstrip("/")
        sign_enabled = bool(stored.get("sign_enabled", True))
        if not base_url:
            run_log.warning("未配置基础地址，STRM 将写入存储直链（无法使用签名解析）")

        stats = {
            "dirs_listed": 0,
            "video_files": 0,
            "strm_created": 0,
            "strm_unchanged": 0,
            "copied": 0,
            "copy_skipped": 0,
            "deleted": 0,
            "cleared": 0,
            "sidecars_deleted": 0,
            "skipped_dirs": 0,
            "errors": 0,
        }
        expected: set[Path] = set()
        visited: set[str] = set()
        cache = await self._load_dir_cache(task.id)
        new_cache: dict[str, float | None] = {}

        async def pause() -> None:
            if delay_max > 0:
                await asyncio.sleep(random.uniform(delay_min, delay_max))

        def apply_mtime(path: Path, modified: float | None) -> None:
            if not preserve_mtime or not modified:
                return
            try:
                os.utime(path, (modified, modified))
            except OSError as exc:
                run_log.debug(f"设置修改时间失败 {path}: {exc}")

        async def copy_entry(entry: Entry, target: Path) -> None:
            if task.mode == "append" and target.exists():
                stats["copy_skipped"] += 1
                return
            if max_copy and entry.size > max_copy:
                run_log.warning(f"跳过复制（超过上限 {max_copy // 1024 // 1024}MB）: {entry.path}")
                stats["copy_skipped"] += 1
                return
            if target.exists() and entry.size and target.stat().st_size == entry.size:
                apply_mtime(target, entry.modified)
                stats["copy_skipped"] += 1
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".part")
            downloaded = 0
            try:
                with tmp.open("wb") as handle:
                    async for chunk in adapter.download(entry.path):
                        handle.write(chunk)
                        downloaded += len(chunk)
                        if max_copy and downloaded > max_copy:
                            raise StorageError("文件超过复制上限")
                if entry.size and downloaded != entry.size:
                    raise StorageError(f"大小不一致（远端 {entry.size}，实际 {downloaded}）")
                os.replace(tmp, target)
                apply_mtime(target, entry.modified)
                stats["copied"] += 1
                run_log.info(f"复制: {entry.path} -> {target}")
            except Exception as exc:
                stats["errors"] += 1
                run_log.warning(f"复制失败 {entry.path}: {exc}")
                with_path = tmp
                if with_path.exists():
                    with_path.unlink(missing_ok=True)
            await pause()

        def build_content(entry: Entry) -> str:
            if secret and sign_enabled and base_url:
                encoded = quote(canonical_path(entry.path).lstrip("/"), safe="/")
                signature = sign_path(secret, storage.id, entry.path)
                return f"{base_url}/s/{storage.id}/{encoded}?sign={signature}"
            return adapter.direct_url(entry.path, entry.sign)

        async def walk(remote_path: str, local_dir: Path) -> None:
            if remote_path in visited:
                return
            visited.add(remote_path)
            local_dir.mkdir(parents=True, exist_ok=True)
            try:
                entries = await adapter.list(remote_path, refresh=task.refresh_before_scan)
            except StorageError as exc:
                stats["errors"] += 1
                run_log.error(f"读取目录失败 {remote_path}: {exc}")
                return
            stats["dirs_listed"] += 1
            run_log.info(f"读取目录: {remote_path}（{len(entries)} 项）")
            await pause()

            for entry in entries:
                name = _safe_segment(entry.name)
                if name is None:
                    run_log.warning(f"跳过非法文件名: {entry.name!r}")
                    continue
                if keyword_blocked(name, entry.is_dir):
                    run_log.debug(f"关键词过滤: {entry.path}")
                    continue
                if illegal_plugin:
                    name = _sanitise_filename(name, illegal_truncate)
                if ignored(name):
                    run_log.debug(f"忽略目录/文件: {entry.path}")
                    continue
                if entry.is_dir:
                    child_local = local_dir / name
                    cached_mtime = cache.get(entry.path)
                    if (
                        task.mtime_check
                        and task.mode in {"incremental", "append"}
                        and entry.modified is not None
                        and cached_mtime is not None
                        and abs(cached_mtime - entry.modified) < 1
                        and child_local.exists()
                    ):
                        stats["skipped_dirs"] += 1
                        run_log.debug(f"跳过未变目录: {entry.path}")
                        new_cache[entry.path] = entry.modified
                        continue
                    await walk(entry.path, child_local)
                    new_cache[entry.path] = entry.modified
                    continue

                extension = Path(name).suffix.lower().lstrip(".")
                if extension in media_exts and entry.size >= threshold:
                    stats["video_files"] += 1
                    target = local_dir / target_strm_name(name, extension)
                    expected.add(target.resolve())
                    content = build_content(entry)
                    if replace_find:
                        content = content.replace(replace_find, replace_with)
                    if target.exists() and not full_overwrite:
                        if task.mode == "append":
                            stats["strm_unchanged"] += 1
                            continue
                        try:
                            existing = target.read_text(encoding="utf-8").strip()
                        except OSError:
                            existing = ""
                        if existing == content:
                            apply_mtime(target, entry.modified)
                            stats["strm_unchanged"] += 1
                            continue
                    target.write_text(content, encoding="utf-8")
                    apply_mtime(target, entry.modified)
                    stats["strm_created"] += 1
                    run_log.info(f"生成: {target}")
                elif extension in copy_exts:
                    if task.copy_enabled:
                        await copy_entry(entry, local_dir / name)
                else:
                    run_log.debug(
                        f"忽略文件: {name} ext={extension!r} size={entry.size} "
                        f"media={extension in media_exts} threshold={threshold}"
                    )

        if clear_output:
            other_roots = await self._other_output_roots(task.id)
            for path in output_root.rglob("*"):
                if not path.is_file():
                    continue
                resolved = path.resolve()
                if any(root == resolved.parent or root in resolved.parents for root in other_roots):
                    continue
                extension = path.suffix.lower().lstrip(".")
                if extension == "strm" or extension in copy_exts:
                    try:
                        path.unlink()
                        stats["cleared"] += 1
                    except OSError:
                        stats["errors"] += 1
            run_log.info(f"一键清除: 删除 {stats['cleared']} 个生成文件")

        await walk(task.remote_path or "/", output_root)
        await self._save_dir_cache(task.id, new_cache)

        if task.mode == "sync":
            other_roots = await self._other_output_roots(task.id)
            for strm_file in output_root.rglob("*.strm"):
                resolved = strm_file.resolve()
                if any(root == resolved.parent or root in resolved.parents for root in other_roots):
                    continue
                if resolved not in expected:
                    try:
                        strm_file.unlink()
                        stats["deleted"] += 1
                        run_log.info(f"删除失效 STRM: {strm_file}")
                        if not task.keep_nfo:
                            stats["sidecars_deleted"] += self._delete_sidecars(strm_file, copy_exts)
                    except OSError as exc:
                        stats["errors"] += 1
                        run_log.warning(f"删除失败 {strm_file}: {exc}")
            self._prune_empty_dirs(output_root)

        return stats

    async def _other_output_roots(self, task_id: int) -> list[Path]:
        async with SessionLocal() as db:
            tasks = (await db.scalars(select(Task).where(Task.id != task_id))).all()
        roots: list[Path] = []
        for task in tasks:
            path = Path(task.local_name or task.name).expanduser()
            if not path.is_absolute():
                path = Path(settings.strm_root) / path
            roots.append(path.resolve())
        return roots

    def _delete_sidecars(self, strm_file: Path, copy_exts: set[str]) -> int:
        """Remove nfo/poster/subtitle files that belong to a deleted STRM.

        Only called when ``keep_nfo`` is disabled; the caller wants the local
        directory to follow the remote tree.
        """
        stem = strm_file.stem
        removed = 0
        for suffix in copy_exts:
            for candidate in (
                strm_file.with_name(f"{stem}.{suffix}"),
                strm_file.with_name(f"{stem}-thumb.{suffix}"),
                strm_file.with_name(f"{stem}-poster.{suffix}"),
                strm_file.with_name(f"{stem}-fanart.{suffix}"),
            ):
                if candidate.exists() and candidate.is_file():
                    try:
                        candidate.unlink()
                        removed += 1
                    except OSError:
                        pass
        return removed

    @staticmethod
    def _output_root(task: Task) -> Path:
        raw = task.local_name or task.name
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = Path(settings.strm_root) / path
        return path.resolve()

    async def _load_plugins(self, db, task: Task) -> dict[str, dict]:
        rows = (await db.scalars(select(Plugin))).all()
        overrides = task.plugin_json if isinstance(task.plugin_json, dict) else {}
        keys = {row.key for row in rows} | set(overrides)
        result: dict[str, dict] = {}
        for row in rows:
            result[row.key] = {"enabled": bool(row.enabled), "config": dict(row.config_json or {})}
        for key in keys:
            item = result.setdefault(key, {"enabled": False, "config": {}})
            override = overrides.get(key)
            if isinstance(override, dict):
                if "enabled" in override:
                    item["enabled"] = bool(override["enabled"])
                if isinstance(override.get("config"), dict):
                    item["config"].update(override["config"])
        return result

    async def _load_dir_cache(self, task_id: int) -> dict[str, float | None]:
        async with SessionLocal() as db:
            rows = (await db.scalars(select(DirCache).where(DirCache.task_id == task_id))).all()
            return {row.path: row.mtime for row in rows}

    async def _save_dir_cache(self, task_id: int, data: dict[str, float | None]) -> None:
        async with SessionLocal() as db:
            await db.execute(delete(DirCache).where(DirCache.task_id == task_id))
            for path, mtime in data.items():
                db.add(DirCache(task_id=task_id, path=path, mtime=mtime))
            await db.commit()

    @staticmethod
    def _prune_empty_dirs(root: Path) -> None:
        for directory in sorted(root.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if directory.is_dir():
                try:
                    directory.rmdir()
                except OSError:
                    pass


task_engine = TaskEngine()
