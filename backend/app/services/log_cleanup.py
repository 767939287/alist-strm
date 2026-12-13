"""Task log trimming and startup retention cleanup."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from app.core.config import settings


def trim_log_file(path: Path, max_lines: int) -> int:
    """Keep only the last ``max_lines`` lines. Returns removed line count."""
    if max_lines <= 0 or not path.exists():
        return 0
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return 0
    path.write_text("\n".join(lines[-max_lines:]) + "\n", encoding="utf-8")
    return len(lines) - max_lines


def cleanup_logs(retention_days: int = 7, task_max_lines: int = 1000) -> dict[str, int]:
    """Delete old rotated app logs and expired task logs; trim task logs.

    The active ``app.log`` is never touched while its handler is open; only
    ``app.log.*`` backups are subject to retention.
    """
    log_dir = settings.log_dir
    removed = 0
    trimmed = 0
    if not log_dir.exists():
        return {"removed": 0, "trimmed": 0}

    cutoff = None
    if retention_days > 0:
        cutoff = datetime.now() - timedelta(days=retention_days)

    for path in log_dir.glob("app.log.*"):
        if cutoff is None or not path.is_file():
            continue
        try:
            if datetime.fromtimestamp(path.stat().st_mtime) < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue

    for directory in log_dir.glob("task_*"):
        if not directory.is_dir():
            continue
        for path in directory.glob("*.log"):
            try:
                if cutoff is not None and datetime.fromtimestamp(path.stat().st_mtime) < cutoff:
                    path.unlink()
                    removed += 1
                    continue
                trimmed += trim_log_file(path, task_max_lines)
            except OSError:
                continue
        try:
            if not any(directory.iterdir()):
                directory.rmdir()
        except OSError:
            pass

    return {"removed": removed, "trimmed": trimmed}
