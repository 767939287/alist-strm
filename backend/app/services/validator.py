"""STRM validation, cleanup and domain replacement."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import httpx

from app.core.config import settings
from app.models import Task

USER_AGENT = "alist-strm-validator/1.0"


def output_root(task: Task) -> Path:
    raw = task.local_name or task.name
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path(settings.strm_root) / path
    return path.resolve()


def _strm_files(root: Path, limit: int) -> list[Path]:
    if not root.is_dir():
        return []
    files: list[Path] = []
    for path in root.rglob("*.strm"):
        if path.is_file():
            files.append(path)
            if len(files) >= limit:
                break
    return files


def _read_url(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


async def _check_one(
    client: httpx.AsyncClient,
    path: Path,
    mode: str,
    semaphore: asyncio.Semaphore,
) -> dict[str, Any] | None:
    url = _read_url(path)
    if not url:
        return {"file": str(path), "url": "", "status": 0, "reason": "STRM 内容为空"}
    if not url.startswith(("http://", "https://")):
        return {"file": str(path), "url": url, "status": 0, "reason": "不是 HTTP 链接"}

    async with semaphore:
        try:
            if mode == "slow":
                response = await client.get(url, headers={"Range": "bytes=0-1023"})
            else:
                response = await client.head(url)
                if response.status_code in (405, 501):
                    response = await client.get(url, headers={"Range": "bytes=0-0"})
            if response.status_code < 400:
                return None
            return {
                "file": str(path),
                "url": url,
                "status": response.status_code,
                "reason": f"HTTP {response.status_code}",
            }
        except httpx.TimeoutException:
            return {"file": str(path), "url": url, "status": 0, "reason": "请求超时"}
        except httpx.HTTPError as exc:
            return {"file": str(path), "url": url, "status": 0, "reason": f"请求失败: {exc}"}


async def validate_task(
    task: Task,
    mode: str = "quick",
    limit: int = 500,
    concurrency: int = 12,
    timeout: float = 10.0,
) -> dict[str, Any]:
    root = output_root(task)
    files = _strm_files(root, limit)
    started = time.perf_counter()
    if not files:
        return {
            "total": 0,
            "valid": 0,
            "invalid": [],
            "mode": mode,
            "duration": 0.0,
            "root": str(root),
        }

    semaphore = asyncio.Semaphore(max(1, concurrency))
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=5.0),
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        results = await asyncio.gather(*(_check_one(client, path, mode, semaphore) for path in files))
    invalid = [item for item in results if item is not None]
    return {
        "total": len(files),
        "valid": len(files) - len(invalid),
        "invalid": invalid,
        "mode": mode,
        "duration": round(time.perf_counter() - started, 2),
        "root": str(root),
    }


def cleanup_files(task: Task, files: list[str]) -> dict[str, Any]:
    root = output_root(task)
    deleted: list[str] = []
    skipped: list[str] = []
    for raw in files:
        path = Path(raw).expanduser().resolve()
        if path.suffix.lower() != ".strm" or (path != root and root not in path.parents):
            skipped.append(raw)
            continue
        if not path.exists():
            skipped.append(raw)
            continue
        try:
            path.unlink()
            deleted.append(str(path))
        except OSError:
            skipped.append(raw)
    for directory in sorted(root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        if directory.is_dir():
            try:
                directory.rmdir()
            except OSError:
                pass
    return {"deleted": deleted, "skipped": skipped, "root": str(root)}


def replace_domain(task: Task, old: str, new: str, dry_run: bool = False) -> dict[str, Any]:
    if not old or not new:
        raise ValueError("旧地址和新地址都不能为空")
    root = output_root(task)
    changed: list[dict[str, str]] = []
    scanned = 0
    for path in _strm_files(root, 100000):
        scanned += 1
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if old not in content:
            continue
        updated = content.replace(old, new)
        if not dry_run:
            try:
                path.write_text(updated, encoding="utf-8")
            except OSError:
                continue
        changed.append({"file": str(path), "before": content[:200], "after": updated[:200]})
    return {"scanned": scanned, "changed": len(changed), "dry_run": dry_run, "items": changed[:200]}
