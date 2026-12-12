"""Process-wide logging: console + rotating file under ``log_dir``."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from app.core.config import settings

_FORMAT = "%(asctime)s - [%(name)s] - %(levelname)s - %(message)s"


def setup_logging() -> None:
    root = logging.getLogger()
    if getattr(root, "_alist_strm_configured", False):
        return

    settings.ensure_dirs()
    root.setLevel(logging.DEBUG if settings.debug else logging.INFO)
    formatter = logging.Formatter(_FORMAT)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    root.addHandler(console)

    file_handler = RotatingFileHandler(
        settings.log_dir / "app.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    root._alist_strm_configured = True  # type: ignore[attr-defined]
