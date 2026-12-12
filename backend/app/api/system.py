"""Application (system) log reader for the sidebar log page."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from app.api.deps import get_current_user
from app.core.config import settings

router = APIRouter(
    prefix="/api/system",
    tags=["system"],
    dependencies=[Depends(get_current_user)],
)

_TAIL_BYTES = 256 * 1024


def _log_path() -> Path:
    return settings.log_dir / "app.log"


def _read_logs(after: int, limit: int) -> dict:
    path = _log_path()
    if not path.exists():
        return {"lines": [], "offset": 0, "size": 0}

    size = path.stat().st_size
    start = after if 0 < after <= size else max(0, size - _TAIL_BYTES)
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        handle.seek(start)
        text = handle.read(max(0, size - start))
    lines = text.splitlines()
    if start > 0 and lines:
        lines = lines[1:]  # drop the partial first line when tailing
    return {"lines": lines[-limit:], "offset": size, "size": size}


@router.get("/logs")
async def system_logs(
    after: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=5000),
) -> dict:
    return await asyncio.to_thread(_read_logs, after, limit)


@router.get("/logs/download")
async def download_system_logs() -> FileResponse:
    path = _log_path()
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename="app.log")
