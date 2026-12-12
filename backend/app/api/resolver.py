"""Signed resolver: turns STRM URLs into 302 redirects to the storage."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.settings import load_settings
from app.core.db import get_db
from app.core.signing import canonical_path, get_sign_secret, verify_sign
from app.models import Storage
from app.storages import StorageError, build_storage

router = APIRouter(tags=["resolver"])


@router.api_route("/s/{storage_id}/{path:path}", methods=["GET", "HEAD"])
async def resolve_media(
    storage_id: int,
    path: str,
    request: Request,
    sign: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    storage = await db.get(Storage, storage_id)
    if storage is None or not storage.enabled:
        raise HTTPException(status_code=404, detail="存储不存在或已停用")

    stored = await load_settings(db)
    if stored.get("sign_enabled", True):
        secret = await get_sign_secret(db)
        if not verify_sign(secret, storage_id, canonical_path(path), sign):
            raise HTTPException(status_code=403, detail="签名无效")

    adapter = build_storage(storage)
    try:
        async with adapter:
            url = await asyncio.wait_for(adapter.resolve(canonical_path(path)), timeout=30)
    except StorageError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=504, detail="解析直链超时") from exc

    if not url or not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=404, detail="本地存储无法通过 URL 播放")

    response = RedirectResponse(url=url, status_code=302)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
