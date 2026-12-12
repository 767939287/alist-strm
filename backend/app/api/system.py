"""Application (system) logs and runtime info."""

from __future__ import annotations

import asyncio
import platform
import sys

import httpx
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.runtime import START_TIME
from app.models import Storage, Task, TaskRun
from app.services.scheduler import scheduler
from app.services.task_engine import task_engine

router = APIRouter(
    prefix="/api/system",
    tags=["system"],
    dependencies=[Depends(get_current_user)],
)

_TAIL_BYTES = 256 * 1024


def _log_dir() -> Path:
    return settings.log_dir


def _safe_name(name: str) -> str:
    candidate = Path(name).name
    if not candidate.startswith("app.log"):
        raise HTTPException(status_code=404, detail="日志文件不存在")
    return candidate


def _read_logs(filename: str, after: int, limit: int) -> dict:
    path = _log_dir() / filename
    if not path.exists():
        return {"lines": [], "offset": 0, "size": 0}
    size = path.stat().st_size
    start = after if 0 < after <= size else max(0, size - _TAIL_BYTES)
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        handle.seek(start)
        text = handle.read(max(0, size - start))
    lines = text.splitlines()
    if start > 0 and lines:
        lines = lines[1:]
    return {"lines": lines[-limit:], "offset": size, "size": size}


def _log_files() -> list[dict]:
    files = []
    for path in _log_dir().glob("app.log*"):
        if path.is_file():
            stat = path.stat()
            files.append({"name": path.name, "size": stat.st_size, "modified": stat.st_mtime})
    files.sort(key=lambda item: item["modified"], reverse=True)
    return files


@router.get("/logs")
async def system_logs(
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=5000),
    file: str = Query(default="app.log"),
) -> dict:
    return await asyncio.to_thread(_read_logs, _safe_name(file), after, limit)


@router.get("/logs/download")
async def download_system_logs(file: str = Query(default="app.log")) -> FileResponse:
    path = _log_dir() / _safe_name(file)
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename=path.name)


@router.get("/log-files")
async def log_files() -> list[dict]:
    return await asyncio.to_thread(_log_files)


@router.delete("/log-files/{name}")
async def delete_log_file(name: str) -> dict[str, bool]:
    path = _log_dir() / _safe_name(name)
    if not path.exists():
        raise HTTPException(status_code=404, detail="日志文件不存在")
    if path.name == "app.log":
        path.write_text("", encoding="utf-8")
    else:
        path.unlink()
    return {"ok": True}


@router.get("/info")
async def system_info(db: AsyncSession = Depends(get_db)) -> dict:
    storages = await db.scalar(select(func.count(Storage.id)))
    tasks = await db.scalar(select(func.count(Task.id)))
    runs = await db.scalar(select(func.count(TaskRun.id)))
    db_size = settings.db_path.stat().st_size if settings.db_path.exists() else 0
    uptime = int((datetime.utcnow() - START_TIME).total_seconds())
    return {
        "version": settings.version,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "uptime_seconds": uptime,
        "database_bytes": db_size,
        "storages": storages or 0,
        "tasks": tasks or 0,
        "runs": runs or 0,
        "running_tasks": sum(1 for task_id in task_engine._running if task_engine.is_running(task_id)),
        "scheduler_jobs": len(scheduler.get_jobs()) if scheduler.running else 0,
        "timezone": settings.tz,
        "max_concurrent_runs": settings.max_concurrent_runs,
    }


def _version_tuple(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in str(value).strip().lstrip("v").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if digits:
            parts.append(int(digits))
        else:
            break
    return tuple(parts)


@router.get("/update-check")
async def update_check() -> dict:
    if not settings.update_url:
        return {"configured": False, "message": "未配置 AS_UPDATE_URL，跳过更新检查"}
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            response = await client.get(settings.update_url)
            response.raise_for_status()
            data = response.json()
    except Exception as exc:  # noqa: BLE001
        return {"configured": True, "error": f"检查更新失败: {exc}"}

    info = data.get("stable") if isinstance(data.get("stable"), dict) else data
    latest = str(info.get("version") or "")
    if not latest:
        return {"configured": True, "error": "更新源缺少 version 字段"}
    has_update = _version_tuple(latest) > _version_tuple(settings.version)
    return {
        "configured": True,
        "current": settings.version,
        "latest": latest,
        "has_update": has_update,
        "url": info.get("download_url") or "",
        "changelog": info.get("changelog") or "",
    }
