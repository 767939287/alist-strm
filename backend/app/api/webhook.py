"""Webhook receiver for QAS / CloudSaver / Emby-style notifications."""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.core.webhook import get_webhook_token, reset_webhook_token
from app.models import Task, WebhookEvent
from app.services.task_engine import TaskBusyError, task_engine
from app.services.validator import output_root

router = APIRouter(tags=["webhook"])

_NAME_KEYS = ("task", "tasks", "strmtask", "strm_task", "task_name")


def _requested_names(payload: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for key in _NAME_KEYS:
        value = payload.get(key)
        if isinstance(value, str):
            names.extend(item.strip() for item in value.split(",") if item.strip())
        elif isinstance(value, list):
            names.extend(str(item).strip() for item in value if str(item).strip())
    deduped: list[str] = []
    for name in names:
        if name not in deduped:
            deduped.append(name)
    return deduped


def _event_text(payload: dict[str, Any]) -> str:
    return str(payload.get("Event") or payload.get("event") or payload.get("type") or "").lower()


def _delete_path(payload: dict[str, Any]) -> str:
    direct = payload.get("path") or payload.get("file")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    item = payload.get("Item")
    if isinstance(item, dict):
        value = item.get("Path") or item.get("path")
        if isinstance(value, str):
            return value.strip()
    return ""


async def _cleanup_local(db: AsyncSession, raw_path: str) -> list[str]:
    target = Path(raw_path).expanduser().resolve()
    if target.suffix.lower() != ".strm":
        return []
    tasks = (await db.scalars(select(Task))).all()
    removed: list[str] = []
    for task in tasks:
        root = output_root(task)
        if target != root and root not in target.parents:
            continue
        if target.exists():
            try:
                target.unlink()
                removed.append(str(target))
            except OSError:
                pass
    return removed


@router.post("/webhook/{token}")
async def receive_webhook(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    expected = await get_webhook_token(db)
    if not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="webhook token 无效")

    try:
        payload = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请求体不是 JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请求体必须是对象")

    started: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    cleaned: list[str] = []

    requested = _requested_names(payload)
    if requested:
        tasks = (await db.scalars(select(Task).where(Task.name.in_(requested)))).all()
        by_name = {task.name: task for task in tasks}
        for name in requested:
            task = by_name.get(name)
            if task is None:
                skipped.append({"task": name, "reason": "任务不存在"})
                continue
            try:
                run_id = await task_engine.start_run(task.id, trigger="webhook")
                started.append({"task": name, "run_id": run_id})
            except TaskBusyError:
                skipped.append({"task": name, "reason": "任务正在运行"})
            except Exception as exc:  # noqa: BLE001
                skipped.append({"task": name, "reason": str(exc)})

    if "deleted" in _event_text(payload):
        path = _delete_path(payload)
        if path:
            cleaned = await _cleanup_local(db, path)

    if not requested and not cleaned:
        skipped.append({"task": "", "reason": "未识别到任务名或删除事件"})

    result = {"started": started, "skipped": skipped, "cleaned": cleaned}
    db.add(
        WebhookEvent(
            payload=json.dumps(payload, ensure_ascii=False)[:4000],
            result=json.dumps(result, ensure_ascii=False)[:4000],
        )
    )
    await db.commit()
    return result


@router.get("/api/webhook/events", dependencies=[Depends(get_current_user)])
async def webhook_events(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (await db.scalars(select(WebhookEvent).order_by(WebhookEvent.id.desc()).limit(30))).all()
    return [
        {
            "id": row.id,
            "created_at": row.created_at,
            "payload": row.payload,
            "result": row.result,
        }
        for row in rows
    ]


@router.get("/api/webhook/info", dependencies=[Depends(get_current_user)])
async def webhook_info(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    token = await get_webhook_token(db)
    return {"token": token, "path": f"/webhook/{token}"}


@router.post("/api/webhook/reset", dependencies=[Depends(get_current_user)])
async def webhook_reset(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    token = await reset_webhook_token(db)
    return {"token": token, "path": f"/webhook/{token}"}
