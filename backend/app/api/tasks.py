"""Task CRUD plus run history and log endpoints (engine lands in M1)."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.models import Storage, Task, TaskRun, User
from app.schemas import TaskIn, TaskOut, normalize_output_dir
from app.services.config_snapshot import snapshot_best_effort
from app.services.scheduler import get_next_run, refresh_jobs, validate_cron
from app.services.task_engine import TaskBusyError, TaskNotFoundError, task_engine
from app.services.validator import cleanup_files, replace_domain, validate_task

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/tasks",
    tags=["tasks"],
    dependencies=[Depends(get_current_user)],
)


def _to_out(
    task: Task,
    storage_name: str | None,
    last_status: str | None = None,
    last_at: Any = None,
) -> TaskOut:
    return TaskOut(
        id=task.id,
        name=task.name,
        storage_id=task.storage_id,
        storage_name=storage_name,
        remote_path=task.remote_path,
        local_name=task.local_name,
        cron=task.cron,
        enabled=task.enabled,
        mode=task.mode,
        mtime_check=task.mtime_check,
        keep_nfo=task.keep_nfo,
        refresh_before_scan=task.refresh_before_scan,
        ignore_dirs=task.ignore_dirs or "",
        copy_enabled=bool(task.copy_enabled),
        delay_min=task.delay_min,
        delay_max=task.delay_max,
        plugin=task.plugin_json or {},
        next_run_at=get_next_run(task.id) or task.next_run_at,
        last_run_status=last_status,
        last_run_at=last_at,
        created_at=task.created_at,
    )


async def _get_task(db: AsyncSession, task_id: int) -> Task:
    task = await db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return task


async def _validate_storage(db: AsyncSession, storage_id: int) -> Storage:
    storage = await db.get(Storage, storage_id)
    if storage is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="选择的存储不存在")
    return storage


async def _ensure_unique_name(db: AsyncSession, name: str, exclude_id: int | None = None) -> None:
    query = select(Task.id).where(Task.name == name)
    if exclude_id is not None:
        query = query.where(Task.id != exclude_id)
    if await db.scalar(query):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务名称已存在")


def _resolved_output(value: str) -> str:
    path = Path(value)
    if not path.is_absolute():
        path = Path(settings.strm_root) / value
    return str(path.resolve()).casefold()


async def _ensure_unique_local_dir(
    db: AsyncSession,
    local_name: str,
    exclude_id: int | None = None,
) -> None:
    query = select(Task.id, Task.local_name)
    if exclude_id is not None:
        query = query.where(Task.id != exclude_id)
    rows = (await db.execute(query)).all()
    candidate = _resolved_output(local_name)
    for _task_id, existing in rows:
        if existing and _resolved_output(existing) == candidate:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="输出目录已被其它任务占用",
            )


@router.get("", response_model=list[TaskOut])
async def list_tasks(db: AsyncSession = Depends(get_db)) -> list[TaskOut]:
    latest = (
        select(TaskRun.task_id, func.max(TaskRun.id).label("run_id"))
        .group_by(TaskRun.task_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(Task, Storage.name, TaskRun.status, TaskRun.finished_at)
            .outerjoin(Storage, Task.storage_id == Storage.id)
            .outerjoin(latest, latest.c.task_id == Task.id)
            .outerjoin(TaskRun, TaskRun.id == latest.c.run_id)
            .order_by(Task.id)
        )
    ).all()
    return [_to_out(task, storage_name, status, finished) for task, storage_name, status, finished in rows]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(payload: TaskIn, db: AsyncSession = Depends(get_db)) -> TaskOut:
    storage = await _validate_storage(db, payload.storage_id)
    await _ensure_unique_name(db, payload.name)
    _validate_cron(payload.cron)
    local_name = normalize_output_dir(payload.local_name or payload.name)
    await _ensure_unique_local_dir(db, local_name)
    task = Task(
        name=payload.name,
        storage_id=payload.storage_id,
        remote_path=payload.remote_path,
        local_name=local_name,
        cron=payload.cron.strip(),
        enabled=payload.enabled,
        mode=payload.mode,
        mtime_check=payload.mtime_check,
        keep_nfo=payload.keep_nfo,
        refresh_before_scan=payload.refresh_before_scan,
        ignore_dirs=payload.ignore_dirs,
        copy_enabled=payload.copy_enabled,
        delay_min=payload.delay_min,
        delay_max=payload.delay_max,
        plugin_json=payload.plugin,
    )
    db.add(task)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务名称或输出目录已存在")
    await db.refresh(task)
    await snapshot_best_effort(db)
    await refresh_jobs()
    return _to_out(task, storage.name)


@router.put("/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: int,
    payload: TaskIn,
    db: AsyncSession = Depends(get_db),
) -> TaskOut:
    task = await _get_task(db, task_id)
    storage = await _validate_storage(db, payload.storage_id)
    await _ensure_unique_name(db, payload.name, exclude_id=task_id)
    _validate_cron(payload.cron)
    local_name = normalize_output_dir(payload.local_name or payload.name)
    await _ensure_unique_local_dir(db, local_name, exclude_id=task_id)

    task.name = payload.name
    task.storage_id = payload.storage_id
    task.remote_path = payload.remote_path
    task.local_name = local_name
    task.cron = payload.cron.strip()
    task.enabled = payload.enabled
    task.mode = payload.mode
    task.mtime_check = payload.mtime_check
    task.keep_nfo = payload.keep_nfo
    task.refresh_before_scan = payload.refresh_before_scan
    task.ignore_dirs = payload.ignore_dirs
    task.copy_enabled = payload.copy_enabled
    task.delay_min = payload.delay_min
    task.delay_max = payload.delay_max
    task.plugin_json = payload.plugin
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务名称或输出目录已存在")
    await db.refresh(task)
    await snapshot_best_effort(db)
    await refresh_jobs()
    return _to_out(task, storage.name)


@router.delete("/{task_id}")
async def delete_task(task_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    task = await _get_task(db, task_id)
    await task_engine.cancel(task_id)
    await db.delete(task)
    await db.commit()
    await snapshot_best_effort(db)
    await refresh_jobs()
    return {"ok": True}


@router.post("/{task_id}/run", status_code=status.HTTP_202_ACCEPTED)
async def run_task(
    task_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _get_task(db, task_id)
    options = {
        "full_overwrite": bool(payload.get("full_overwrite")),
        "clear_output": bool(payload.get("clear_output")),
    }
    try:
        run_id = await task_engine.start_run(task_id, trigger="manual", options=options)
    except TaskBusyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"run_id": run_id, "status": "started"}


@router.post("/{task_id}/enabled")
async def set_task_enabled(
    task_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    task = await _get_task(db, task_id)
    task.enabled = bool(payload.get("enabled", True))
    await db.commit()
    await snapshot_best_effort(db)
    await refresh_jobs()
    return {"ok": True, "enabled": task.enabled}


@router.post("/{task_id}/clone", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def clone_task(task_id: int, db: AsyncSession = Depends(get_db)) -> TaskOut:
    task = await _get_task(db, task_id)
    storage = await _validate_storage(db, task.storage_id)

    base_name = f"{task.name} - 副本"
    name = base_name
    index = 2
    while await db.scalar(select(Task.id).where(Task.name == name)):
        name = f"{base_name} {index}"
        index += 1

    base_local = task.local_name or task.name
    local_name = normalize_output_dir(f"{base_local}-copy")
    index = 2
    while True:
        rows = (await db.scalars(select(Task.local_name).where(Task.id != task.id))).all()
        if all((existing or "").casefold() != local_name.casefold() for existing in rows):
            break
        local_name = normalize_output_dir(f"{base_local}-copy-{index}")
        index += 1

    clone = Task(
        name=name,
        storage_id=task.storage_id,
        remote_path=task.remote_path,
        local_name=local_name,
        cron=task.cron,
        enabled=task.enabled,
        mode=task.mode,
        mtime_check=task.mtime_check,
        keep_nfo=task.keep_nfo,
        refresh_before_scan=task.refresh_before_scan,
        ignore_dirs=task.ignore_dirs,
        copy_enabled=task.copy_enabled,
        delay_min=task.delay_min,
        delay_max=task.delay_max,
        plugin_json=dict(task.plugin_json or {}),
    )
    db.add(clone)
    await db.commit()
    await db.refresh(clone)
    await snapshot_best_effort(db)
    await refresh_jobs()
    return _to_out(clone, storage.name)


@router.post("/{task_id}/cancel")
async def cancel_task(task_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    await _get_task(db, task_id)
    canceled = await task_engine.cancel(task_id)
    if not canceled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="任务当前没有在运行")
    return {"ok": True}


@router.get("/{task_id}/runs")
async def list_runs(task_id: int, db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    await _get_task(db, task_id)
    runs = (
        await db.scalars(select(TaskRun).where(TaskRun.task_id == task_id).order_by(TaskRun.id.desc()))
    ).all()
    return [
        {
            "id": run.id,
            "status": run.status,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "stats": run.stats_json or {},
            "error": run.error,
        }
        for run in runs
    ]


def _log_file(task_id: int, run_id: int | None) -> Path:
    directory = settings.log_dir / f"task_{task_id}"
    if run_id is None:
        return directory / "latest.log"
    return directory / f"{run_id}.log"


def _read_log_tail(path: Path, after: int, limit: int) -> dict[str, Any]:
    if not path.exists():
        return {"lines": [], "offset": 0, "eof": True}
    size = path.stat().st_size
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        handle.seek(min(after, size))
        lines: list[str] = []
        for _ in range(limit):
            line = handle.readline()
            if not line:
                break
            lines.append(line.rstrip("\n"))
        position = handle.tell()
    return {"lines": lines, "offset": position, "eof": position >= size}


def _read_log_items(path: Path, after: int, limit: int) -> dict[str, Any]:
    if not path.exists():
        return {"items": [], "offset": after, "eof": True}
    size = path.stat().st_size
    if after > size:
        after = 0
    items: list[tuple[str, int]] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        handle.seek(after)
        for _ in range(limit):
            line = handle.readline()
            if not line:
                break
            items.append((line.rstrip("\n"), handle.tell()))
    return {"items": items, "offset": items[-1][1] if items else after, "eof": not items}


@router.post("/{task_id}/validate")
async def validate_strm(
    task_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await _get_task(db, task_id)
    mode = str(payload.get("mode") or "quick").lower()
    if mode not in {"quick", "slow"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="mode 只能是 quick 或 slow")
    limit = max(1, min(int(payload.get("limit") or 500), 5000))
    return await validate_task(task, mode=mode, limit=limit)


@router.post("/{task_id}/cleanup")
async def cleanup_strm(
    task_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await _get_task(db, task_id)
    files = payload.get("files") or []
    if not isinstance(files, list) or not all(isinstance(item, str) for item in files):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="files 必须是字符串数组")
    return cleanup_files(task, files)


@router.post("/{task_id}/replace-domain")
async def replace_task_domain(
    task_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await _get_task(db, task_id)
    old = str(payload.get("old") or "").strip()
    new = str(payload.get("new") or "").strip()
    dry_run = bool(payload.get("dry_run", False))
    try:
        return await asyncio.to_thread(replace_domain, task, old, new, dry_run)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/{task_id}/logs/download")
async def download_logs(
    task_id: int,
    run_id: int | None = None,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    await _get_task(db, task_id)
    path = _log_file(task_id, run_id)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="日志文件不存在")
    return FileResponse(
        path,
        media_type="text/plain; charset=utf-8",
        filename=f"task-{task_id}-{run_id if run_id is not None else 'latest'}.log",
    )


@router.get("/{task_id}/logs")
async def task_logs(
    task_id: int,
    run_id: int | None = None,
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _get_task(db, task_id)
    return await asyncio.to_thread(_read_log_tail, _log_file(task_id, run_id), after, limit)


@router.get("/{task_id}/logs/stream")
async def stream_task_logs(
    task_id: int,
    request: Request,
    run_id: int | None = None,
    after: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    await _get_task(db, task_id)
    path = _log_file(task_id, run_id)
    last_event_id = request.headers.get("last-event-id", "")
    if last_event_id.isdigit():
        after = max(after, int(last_event_id))

    async def event_stream():
        nonlocal after
        yield "retry: 3000\n\n"
        idle = 0
        while True:
            data = await asyncio.to_thread(_read_log_items, path, after, 500)
            if data["offset"] < after:  # file was trimmed/rotated
                after = 0
                continue
            for line, position in data["items"]:
                payload = json.dumps({"run_id": run_id, "line": line}, ensure_ascii=False)
                yield f"id: {position}\nevent: log\ndata: {payload}\n\n"
                after = position
                idle = 0
            if await request.is_disconnected():
                break
            if data["items"]:
                continue
            idle += 1
            if idle % 30 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _validate_cron(expression: str) -> None:
    try:
        validate_cron(expression)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
