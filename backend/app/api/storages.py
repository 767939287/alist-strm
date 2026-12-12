"""Storage CRUD.  Driver connectivity and browsing arrive in milestone M1."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import Storage, User
from app.services.config_snapshot import snapshot_best_effort
from app.storages import StorageError, build_storage
from app.schemas import StorageIn, StorageOut

router = APIRouter(
    prefix="/api/storages",
    tags=["storages"],
    dependencies=[Depends(get_current_user)],
)

_SECRET_KEYS = {"token", "password", "api_key", "secret", "cookie"}


def _mask_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: ("***" if key.lower() in _SECRET_KEYS and item else _mask_value(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_mask_value(item) for item in value]
    return value


def mask_config(config: dict[str, Any]) -> dict[str, Any]:
    return _mask_value(config or {})


def _merge_value(new_value: Any, old_value: Any) -> Any:
    if isinstance(new_value, dict):
        old_dict = old_value if isinstance(old_value, dict) else {}
        return {key: _merge_value(item, old_dict.get(key)) for key, item in new_value.items()}
    if new_value == "***":
        return old_value
    return new_value


def merge_secrets(new_config: dict[str, Any], old_config: dict[str, Any]) -> dict[str, Any]:
    """Keep existing secrets when the client sends back the mask."""
    return _merge_value(new_config, old_config)


def to_out(storage: Storage) -> StorageOut:
    return StorageOut(
        id=storage.id,
        name=storage.name,
        driver=storage.driver,
        config=mask_config(storage.config_json or {}),
        enabled=storage.enabled,
        created_at=storage.created_at,
    )


async def _get_storage(db: AsyncSession, storage_id: int) -> Storage:
    storage = await db.get(Storage, storage_id)
    if storage is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="存储不存在")
    return storage


@router.get("", response_model=list[StorageOut])
async def list_storages(db: AsyncSession = Depends(get_db)) -> list[StorageOut]:
    rows = (await db.scalars(select(Storage).order_by(Storage.id))).all()
    return [to_out(row) for row in rows]


@router.post("", response_model=StorageOut, status_code=status.HTTP_201_CREATED)
async def create_storage(payload: StorageIn, db: AsyncSession = Depends(get_db)) -> StorageOut:
    exists = await db.scalar(select(Storage.id).where(Storage.name == payload.name))
    if exists:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="存储名称已存在")
    storage = Storage(
        name=payload.name,
        driver=payload.driver,
        config_json=payload.config,
        enabled=payload.enabled,
    )
    db.add(storage)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="存储名称已存在")
    await db.refresh(storage)
    await snapshot_best_effort(db)
    return to_out(storage)


@router.put("/{storage_id}", response_model=StorageOut)
async def update_storage(
    storage_id: int,
    payload: StorageIn,
    db: AsyncSession = Depends(get_db),
) -> StorageOut:
    storage = await _get_storage(db, storage_id)
    duplicate = await db.scalar(
        select(Storage.id).where(Storage.name == payload.name, Storage.id != storage_id)
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="存储名称已存在")

    storage.name = payload.name
    storage.driver = payload.driver
    storage.config_json = merge_secrets(payload.config, storage.config_json or {})
    storage.enabled = payload.enabled
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="存储名称已存在")
    await db.refresh(storage)
    await snapshot_best_effort(db)
    return to_out(storage)


@router.post("/{storage_id}/enabled")
async def set_storage_enabled(
    storage_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    storage = await _get_storage(db, storage_id)
    storage.enabled = bool(payload.get("enabled", True))
    await db.commit()
    await snapshot_best_effort(db)
    return {"ok": True, "enabled": storage.enabled}


@router.delete("/{storage_id}")
async def delete_storage(storage_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    storage = await _get_storage(db, storage_id)
    await db.delete(storage)
    await db.commit()
    await snapshot_best_effort(db)
    return {"ok": True}


@router.post("/{storage_id}/test")
async def test_storage(storage_id: int, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    storage = await _get_storage(db, storage_id)
    try:
        adapter = build_storage(storage)
        async with adapter:
            details = await asyncio.wait_for(adapter.test(), timeout=20)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="连接存储超时") from exc
    return {"ok": True, "details": details}


@router.get("/{storage_id}/browse")
async def browse_storage(
    storage_id: int,
    path: str = "/",
    refresh: bool = False,
    offset: int = 0,
    limit: int = 200,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    storage = await _get_storage(db, storage_id)
    try:
        adapter = build_storage(storage)
        async with adapter:
            entries = await asyncio.wait_for(adapter.list(path, refresh=refresh), timeout=30)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="读取目录超时") from exc
    total = len(entries)
    entries = entries[max(0, offset): max(0, offset) + max(1, min(limit, 1000))]
    return {
        "path": path,
        "count": len(entries),
        "total": total,
        "offset": offset,
        "limit": limit,
        "entries": [
            {
                "name": entry.name,
                "path": entry.path,
                "is_dir": entry.is_dir,
                "size": entry.size,
                "modified": entry.modified,
                "sign": entry.sign,
            }
            for entry in entries
        ],
    }


def _require_path(payload: dict[str, Any], key: str = "path") -> str:
    value = str(payload.get(key) or "").strip()
    if not value:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"缺少 {key}")
    return value


async def _mutate(storage, action) -> dict[str, bool]:
    try:
        adapter = build_storage(storage)
        async with adapter:
            await action(adapter)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/{storage_id}/mkdir")
async def mkdir(
    storage_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    storage = await _get_storage(db, storage_id)
    path = _require_path(payload)
    return await _mutate(storage, lambda adapter: adapter.mkdir(path))


@router.post("/{storage_id}/rename")
async def rename(
    storage_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    storage = await _get_storage(db, storage_id)
    path = _require_path(payload)
    new_name = str(payload.get("new_name") or "").strip()
    if not new_name or "/" in new_name:
        raise HTTPException(status_code=422, detail="新名称非法")
    return await _mutate(storage, lambda adapter: adapter.rename(path, new_name))


@router.post("/{storage_id}/move")
async def move(
    storage_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    storage = await _get_storage(db, storage_id)
    path = _require_path(payload)
    destination = _require_path(payload, "destination")
    return await _mutate(storage, lambda adapter: adapter.move(path, destination))


@router.post("/{storage_id}/remove")
async def remove(
    storage_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    storage = await _get_storage(db, storage_id)
    path = _require_path(payload)
    return await _mutate(storage, lambda adapter: adapter.remove(path))


@router.get("/{storage_id}/link")
async def link(
    storage_id: int,
    path: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    storage = await _get_storage(db, storage_id)
    try:
        adapter = build_storage(storage)
        async with adapter:
            url = await adapter.link(path)
    except StorageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"url": url}


@router.post("/{storage_id}/batch-rename")
async def batch_rename(
    storage_id: int,
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    storage = await _get_storage(db, storage_id)
    paths = payload.get("paths") or []
    if not isinstance(paths, list) or not paths or len(paths) > 500:
        raise HTTPException(status_code=422, detail="paths 必须是 1~500 个路径")
    mode = str(payload.get("mode") or "regex")
    renamed: list[dict[str, str]] = []
    errors: list[str] = []

    pattern = str(payload.get("pattern") or "")
    replacement = str(payload.get("replacement") or "")
    template = str(payload.get("template") or "{name}.{ext}")
    prefix = str(payload.get("prefix") or "")
    suffix = str(payload.get("suffix") or "")
    start = int(payload.get("start") or 1)
    padding = max(1, int(payload.get("padding") or 2))

    if mode in {"regex", "sequence", "template"} and mode == "regex" and pattern:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise HTTPException(status_code=422, detail=f"正则表达式无效: {exc}") from exc

    try:
        adapter = build_storage(storage)
        async with adapter:
            for index, raw_path in enumerate(paths):
                path = str(raw_path)
                name = path.rstrip("/").rsplit("/", 1)[-1]
                stem, dot, extension = name.rpartition(".")
                if not dot:
                    stem, extension = name, ""
                if mode == "regex":
                    if not pattern:
                        errors.append(f"{name}: 缺少 pattern")
                        continue
                    new_name = re.sub(pattern, replacement, name)
                elif mode == "sequence":
                    new_name = f"{prefix}{str(start + index).zfill(padding)}{suffix}"
                elif mode == "template":
                    new_name = template.replace("{name}", stem).replace("{ext}", extension)
                else:
                    errors.append(f"{name}: 未知模式 {mode}")
                    continue
                if new_name == name:
                    continue
                if not new_name or "/" in new_name:
                    errors.append(f"{name}: 新名称非法")
                    continue
                try:
                    await adapter.rename(path, new_name)
                    renamed.append({"from": path, "to": new_name})
                except StorageError as exc:
                    errors.append(f"{name}: {exc}")
    except StorageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"renamed": renamed, "errors": errors}
