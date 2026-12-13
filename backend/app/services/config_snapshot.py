"""config.yaml snapshot: human-readable mirror of the database.

SQLite stays the source of truth; the snapshot is for inspection/backup and
for bootstrapping a fresh instance.  The file is written atomically with 0600
permissions because storage configs contain credentials.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Plugin, Setting, Storage, Task
from app.schemas import normalize_output_dir

logger = logging.getLogger(__name__)

SNAPSHOT_PATH = settings.data_dir / "config.yaml"
_SECRET_SETTINGS = {"sign_secret", "webhook_token"}
_SETTINGS_EXPORTED = {
    "media_extensions",
    "size_threshold_mb",
    "copy_extensions",
    "max_copy_mb",
    "preserve_mtime",
    "base_url",
    "url_encode",
    "sign_enabled",
    "refresh_before_scan_default",
    "task_log_max_lines",
    "log_retention_days",
}


async def export_data(db: AsyncSession) -> dict[str, Any]:
    storages = (await db.scalars(select(Storage).order_by(Storage.id))).all()
    tasks = (await db.scalars(select(Task).order_by(Task.id))).all()
    plugins = (await db.scalars(select(Plugin).order_by(Plugin.id))).all()
    setting_rows = (await db.scalars(select(Setting))).all()
    settings_map = {
        row.key: row.value
        for row in setting_rows
        if row.key in _SETTINGS_EXPORTED and row.key not in _SECRET_SETTINGS
    }

    storage_names = {storage.id: storage.name for storage in storages}
    return {
        "version": 1,
        "settings": settings_map,
        "storages": [
            {
                "name": storage.name,
                "driver": storage.driver,
                "config": dict(storage.config_json or {}),
                "enabled": bool(storage.enabled),
            }
            for storage in storages
        ],
        "tasks": [
            {
                "name": task.name,
                "storage": storage_names.get(task.storage_id),
                "remote_path": task.remote_path,
                "local_name": task.local_name,
                "cron": task.cron,
                "enabled": bool(task.enabled),
                "mode": task.mode,
                "mtime_check": bool(task.mtime_check),
                "keep_nfo": bool(task.keep_nfo),
                "refresh_before_scan": bool(task.refresh_before_scan),
                "delay_min": task.delay_min,
                "delay_max": task.delay_max,
                "plugin": dict(task.plugin_json or {}),
            }
            for task in tasks
        ],
        "plugins": [
            {"key": plugin.key, "enabled": bool(plugin.enabled), "config": dict(plugin.config_json or {})}
            for plugin in plugins
        ],
    }


def dumps(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def _atomic_write(text: str) -> None:
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".config.", dir=str(SNAPSHOT_PATH.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, SNAPSHOT_PATH)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


async def write_snapshot(db: AsyncSession) -> Path:
    data = await export_data(db)
    _atomic_write(dumps(data))
    return SNAPSHOT_PATH


async def snapshot_best_effort(db: AsyncSession) -> None:
    try:
        await write_snapshot(db)
    except Exception:  # noqa: BLE001 - never fail the API because of the mirror
        logger.exception("写入 config.yaml 失败")


async def import_data(db: AsyncSession, data: dict[str, Any], replace: bool = False) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("config.yaml 顶层必须是对象")

    errors: list[str] = []
    storages = {storage.name: storage for storage in (await db.scalars(select(Storage))).all()}
    for item in data.get("storages") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        driver = str(item.get("driver") or "openlist")
        if driver not in {"openlist", "webdav", "local"}:
            errors.append(f"跳过存储 {name}: 不支持的驱动 {driver}")
            continue
        config = item.get("config") if isinstance(item.get("config"), dict) else {}
        storage = storages.get(name)
        if storage is None:
            storage = Storage(name=name, driver=driver, config_json=config, enabled=bool(item.get("enabled", True)))
            db.add(storage)
            storages[name] = storage
        else:
            storage.driver = driver
            storage.config_json = config
            storage.enabled = bool(item.get("enabled", True))
    await db.flush()

    tasks = {task.name: task for task in (await db.scalars(select(Task))).all()}
    plugin_map = {plugin.key: plugin for plugin in (await db.scalars(select(Plugin))).all()}
    yaml_storage_names = {
        str(item.get("name") or "").strip()
        for item in (data.get("storages") or [])
        if isinstance(item, dict)
    }
    yaml_task_names = {
        str(item.get("name") or "").strip()
        for item in (data.get("tasks") or [])
        if isinstance(item, dict)
    }
    yaml_plugin_keys = {
        str(item.get("key") or "").strip()
        for item in (data.get("plugins") or [])
        if isinstance(item, dict)
    }
    task_count = 0
    for item in data.get("tasks") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        storage_name = str(item.get("storage") or "").strip()
        storage = storages.get(storage_name)
        if not name or storage is None:
            errors.append(f"跳过任务 {name or '?'}: 存储不存在")
            continue
        try:
            local_name = normalize_output_dir(str(item.get("local_name") or name))
        except ValueError as exc:
            errors.append(f"跳过任务 {name}: {exc}")
            continue
        mode = str(item.get("mode") or "incremental")
        if mode not in {"incremental", "sync", "append"}:
            mode = "incremental"
        values = {
            "storage_id": storage.id,
            "remote_path": str(item.get("remote_path") or "/"),
            "local_name": local_name,
            "cron": str(item.get("cron") or ""),
            "enabled": bool(item.get("enabled", True)),
            "mode": mode,
            "mtime_check": bool(item.get("mtime_check", False)),
            "keep_nfo": bool(item.get("keep_nfo", False)),
            "refresh_before_scan": bool(item.get("refresh_before_scan", False)),
            "delay_min": int(item.get("delay_min", 1) or 1),
            "delay_max": int(item.get("delay_max", 3) or 3),
            "plugin_json": item.get("plugin") if isinstance(item.get("plugin"), dict) else {},
        }
        task = tasks.get(name)
        if task is None:
            task = Task(name=name, **values)
            db.add(task)
            tasks[name] = task
        else:
            for key, value in values.items():
                setattr(task, key, value)
        task_count += 1

    plugin_count = 0
    for item in data.get("plugins") or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()
        if not key:
            continue
        plugin = plugin_map.get(key)
        config = item.get("config") if isinstance(item.get("config"), dict) else {}
        if plugin is None:
            plugin = Plugin(key=key, enabled=bool(item.get("enabled", False)), config_json=config)
            db.add(plugin)
            plugin_map[key] = plugin
        else:
            plugin.enabled = bool(item.get("enabled", False))
            plugin.config_json = config
        plugin_count += 1

    settings_count = 0
    for key, value in (data.get("settings") or {}).items():
        if key not in _SETTINGS_EXPORTED:
            continue
        row = await db.get(Setting, key)
        encoded = str(value) if not isinstance(value, str) else value
        if row is None:
            db.add(Setting(key=key, value=encoded))
        else:
            row.value = encoded
        settings_count += 1

    if replace:
        for name, task in list(tasks.items()):
            if name not in yaml_task_names:
                await db.delete(task)
        for name, storage in list(storages.items()):
            if name not in yaml_storage_names:
                await db.delete(storage)
        for key, plugin in list(plugin_map.items()):
            if key not in yaml_plugin_keys:
                await db.delete(plugin)

    await db.commit()
    await snapshot_best_effort(db)
    return {
        "storages": len(storages),
        "tasks": task_count,
        "plugins": plugin_count,
        "settings": settings_count,
        "errors": errors,
    }
