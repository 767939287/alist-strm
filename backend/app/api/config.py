"""config.yaml export/import endpoints."""

from __future__ import annotations

from typing import Any

import yaml
from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.services.config_snapshot import SNAPSHOT_PATH, dumps, export_data, import_data
from app.services.scheduler import refresh_jobs

router = APIRouter(
    prefix="/api/config",
    tags=["config"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/export")
async def export_config(db: AsyncSession = Depends(get_db)) -> Response:
    data = await export_data(db)
    return Response(
        content=dumps(data),
        media_type="application/x-yaml; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="config.yaml"'},
    )


@router.post("/reload")
async def reload_config(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    if not SNAPSHOT_PATH.exists():
        raise HTTPException(status_code=404, detail="config.yaml 不存在")
    try:
        data = yaml.safe_load(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise HTTPException(status_code=422, detail=f"YAML 解析失败: {exc}") from exc
    try:
        result = await import_data(db, data, replace=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await refresh_jobs()
    return {"path": str(SNAPSHOT_PATH), **result}


@router.post("/import")
async def import_config(
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    text = payload.get("yaml")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="缺少 yaml 内容")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"YAML 解析失败: {exc}") from exc
    try:
        result = await import_data(db, data, replace=bool(payload.get("replace", False)))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    await refresh_jobs()
    return result
