"""Local filesystem adapter (mainly for tests and local media dirs)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, AsyncIterator

from .base import Entry, StorageAdapter, StorageError, join_path


class LocalAdapter(StorageAdapter):
    kind = "local"

    def __init__(self, config: dict[str, Any]):
        super().__init__(config)
        root = str(self.config.get("root") or "")
        if not root:
            raise StorageError("本地根路径未配置")
        self.root = Path(root).expanduser().resolve()

    def _abs(self, path: str) -> Path:
        relative = (path or "/").lstrip("/")
        target = (self.root / relative).resolve()
        if target != self.root and self.root not in target.parents:
            raise StorageError("路径越界")
        return target

    async def test(self) -> dict[str, Any]:
        if not self.root.is_dir():
            raise StorageError(f"目录不存在: {self.root}")
        return {"driver": self.kind, "root": str(self.root)}

    async def list(self, path: str, refresh: bool = False) -> list[Entry]:
        directory = self._abs(path)
        if not directory.is_dir():
            raise StorageError(f"目录不存在: {path}")
        entries: list[Entry] = []
        with os.scandir(directory) as iterator:
            for item in iterator:
                try:
                    stat = item.stat(follow_symlinks=False)
                except OSError:
                    continue
                entries.append(
                    Entry(
                        name=item.name,
                        path=join_path(path or "/", item.name),
                        is_dir=item.is_dir(follow_symlinks=False),
                        size=stat.st_size,
                        modified=stat.st_mtime,
                    )
                )
        entries.sort(key=lambda entry: (not entry.is_dir, entry.name.lower()))
        return entries

    def direct_url(self, path: str, sign: str = "") -> str:
        return str(self._abs(path))

    async def resolve(self, path: str) -> str:
        return self.direct_url(path)

    async def mkdir(self, path: str) -> None:
        self._abs(path).mkdir(parents=True, exist_ok=True)

    async def rename(self, path: str, new_name: str) -> None:
        source = self._abs(path)
        target = source.with_name(new_name)
        source.rename(target)

    async def move(self, path: str, destination: str) -> None:
        source = self._abs(path)
        target_dir = self._abs(destination)
        target_dir.mkdir(parents=True, exist_ok=True)
        source.rename(target_dir / source.name)

    async def remove(self, path: str) -> None:
        import shutil

        target = self._abs(path)
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()

    async def download(self, path: str) -> AsyncIterator[bytes]:
        target = self._abs(path)
        if not target.is_file():
            raise StorageError(f"文件不存在: {path}")
        with target.open("rb") as handle:
            while chunk := handle.read(64 * 1024):
                yield chunk
