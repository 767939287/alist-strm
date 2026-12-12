"""Storage adapters: OpenList/AList, WebDAV and local filesystem."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.models import Storage

from .base import Entry, StorageAdapter, StorageError
from .local import LocalAdapter
from .openlist import OpenListAdapter
from .webdav import WebDAVAdapter


@dataclass
class StorageHandle:
    id: int
    name: str
    driver: str
    config: dict[str, Any] = field(default_factory=dict)
    adapter: StorageAdapter | None = None


def build_storage(storage: Storage | StorageHandle) -> StorageAdapter:
    driver = storage.driver
    config = dict(storage.config_json if isinstance(storage, Storage) else storage.config)
    if driver == "openlist":
        return OpenListAdapter(config)
    if driver == "webdav":
        return WebDAVAdapter(config)
    if driver == "local":
        return LocalAdapter(config)
    raise StorageError(f"不支持的存储驱动: {driver}")


def storage_handle(storage: Storage) -> StorageHandle:
    return StorageHandle(
        id=storage.id,
        name=storage.name,
        driver=storage.driver,
        config=dict(storage.config_json or {}),
    )


__all__ = [
    "Entry",
    "StorageAdapter",
    "StorageError",
    "StorageHandle",
    "LocalAdapter",
    "OpenListAdapter",
    "WebDAVAdapter",
    "build_storage",
    "storage_handle",
]
