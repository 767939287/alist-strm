"""Global settings stored as key/value pairs."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings as app_settings
from app.core.db import get_db
from app.models import Setting
from app.core.signing import reset_sign_secret
from app.services.config_snapshot import snapshot_best_effort

router = APIRouter(
    prefix="/api/settings",
    tags=["settings"],
    dependencies=[Depends(get_current_user)],
)

DEFAULTS: dict[str, Any] = {
    "media_extensions": "mp4,mkv,avi,mov,flv,m4v,ts,m2ts,mpg,wmv,vob",
    "size_threshold_mb": 2,
    "copy_extensions": "nfo,jpg,png,ass,srt",
    "base_url": "",
    "url_encode": True,
    "sign_enabled": True,
    "strm_root": str(app_settings.strm_root),
    "refresh_before_scan_default": False,
    "max_copy_mb": 0,
    "preserve_mtime": True,
    "task_log_max_lines": 1000,
    "log_retention_days": 7,
}


def _decode(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


async def load_settings(db: AsyncSession) -> dict[str, Any]:
    """Stored values merged over defaults; always returns every known key."""
    rows = (await db.scalars(select(Setting))).all()
    values: dict[str, Any] = {}
    for row in rows:
        values[row.key] = _decode(row.value)
    merged = dict(DEFAULTS)
    merged.update({key: value for key, value in values.items() if key in DEFAULTS})
    return merged


@router.get("")
async def get_settings(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await load_settings(db)


@router.post("/sign-secret/rotate")
async def rotate_sign_secret(db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    await reset_sign_secret(db)
    return {"rotated": True}


@router.put("")
async def update_settings(payload: dict[str, Any], db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    unknown = [key for key in payload if key not in DEFAULTS]
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的设置项: {', '.join(unknown)}",
        )
    if "strm_root" in payload:
        requested = str(payload.pop("strm_root"))
        if requested != str(DEFAULTS["strm_root"]):
            raise HTTPException(status_code=400, detail="生成根目录由部署环境决定，暂不可在线修改")

    for key, value in payload.items():
        if key in {"media_extensions", "copy_extensions"} and not isinstance(value, str):
            raise HTTPException(status_code=400, detail=f"{key} 必须是逗号分隔的字符串")
        if key == "size_threshold_mb":
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise HTTPException(status_code=400, detail="size_threshold_mb 必须是非负整数")
        if key in {"task_log_max_lines", "log_retention_days"}:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise HTTPException(status_code=400, detail=f"{key} 必须是非负整数")

        row = await db.get(Setting, key)
        encoded = _encode(value)
        if row is None:
            db.add(Setting(key=key, value=encoded))
        else:
            row.value = encoded
    await db.commit()
    await snapshot_best_effort(db)

    stored = await load_settings(db)
    merged = dict(DEFAULTS)
    merged.update({key: value for key, value in stored.items() if key in DEFAULTS})
    return merged
