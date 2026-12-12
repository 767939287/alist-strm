"""Common storage adapter contract."""

from __future__ import annotations

import posixpath
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, AsyncIterator


class StorageError(RuntimeError):
    """Raised when a storage operation fails; message is safe for logs/UI."""


@dataclass
class Entry:
    name: str
    path: str
    is_dir: bool
    size: int = 0
    modified: float | None = None
    sign: str = ""


def join_path(parent: str, name: str) -> str:
    parent = parent or "/"
    return posixpath.join(parent if parent != "/" else "/", name)


class StorageAdapter(ABC):
    kind = "base"

    def __init__(self, config: dict[str, Any]):
        self.config = config or {}

    @abstractmethod
    async def test(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def list(self, path: str, refresh: bool = False) -> list[Entry]:
        raise NotImplementedError

    @abstractmethod
    async def resolve(self, path: str) -> str:
        """Return a playable/downloadable URL for the entry."""
        raise NotImplementedError

    @abstractmethod
    def direct_url(self, path: str, sign: str = "") -> str:
        """Build a URL without any network call (may omit signatures)."""
        raise NotImplementedError

    async def mkdir(self, path: str) -> None:
        raise StorageError(f"{self.kind} 驱动不支持新建目录")

    async def rename(self, path: str, new_name: str) -> None:
        raise StorageError(f"{self.kind} 驱动不支持重命名")

    async def move(self, path: str, destination: str) -> None:
        raise StorageError(f"{self.kind} 驱动不支持移动")

    async def remove(self, path: str) -> None:
        raise StorageError(f"{self.kind} 驱动不支持删除")

    async def link(self, path: str) -> str:
        return await self.resolve(path)

    async def download(self, path: str) -> AsyncIterator[bytes]:
        raise StorageError(f"{self.kind} 驱动不支持直接下载")

    async def aclose(self) -> None:
        return None

    async def __aenter__(self) -> "StorageAdapter":
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self.aclose()
