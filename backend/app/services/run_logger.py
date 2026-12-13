"""Per-run logger: rotating-free run file + live log hub."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from app.core.config import settings
from app.services.log_cleanup import trim_log_file
from app.services.log_hub import log_hub


class RunLogger:
    def __init__(self, task_id: int, run_id: int):
        self.task_id = task_id
        self.run_id = run_id
        directory = settings.log_dir / f"task_{task_id}"
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / f"{run_id}.log"
        self._logger = logging.getLogger(f"alist_strm.run.{task_id}.{run_id}")
        self._logger.setLevel(logging.DEBUG)
        self._logger.propagate = False
        for handler in list(self._logger.handlers):
            self._logger.removeHandler(handler)
            handler.close()
        formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
        file_handler = logging.FileHandler(self.path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        self._logger.addHandler(file_handler)
        self._handler = file_handler

        # ``latest.log`` is a convenience copy for the "no run id" log view.
        latest = directory / "latest.log"
        latest_handler = logging.FileHandler(latest, mode="w", encoding="utf-8")
        latest_handler.setFormatter(formatter)
        self._logger.addHandler(latest_handler)
        self._latest_handler = latest_handler

    def _emit(self, level: str, message: str) -> None:
        stamp = datetime.now().strftime("%m-%d %H:%M:%S")
        line = f"{stamp} - {level} - {message}"
        log_hub.publish(self.task_id, {"run_id": self.run_id, "line": line, "level": level.lower()})

    def info(self, message: str) -> None:
        self._logger.info(message)
        self._emit("INFO", message)

    def warning(self, message: str) -> None:
        self._logger.warning(message)
        self._emit("WARNING", message)

    def error(self, message: str) -> None:
        self._logger.error(message)
        self._emit("ERROR", message)

    def debug(self, message: str) -> None:
        self._logger.debug(message)

    def close(self) -> None:
        for handler in list(self._logger.handlers):
            self._logger.removeHandler(handler)
            handler.close()

    def trim(self, max_lines: int) -> int:
        """Trim both the run file and latest.log after handlers are closed."""
        removed = trim_log_file(self.path, max_lines)
        removed += trim_log_file(self.path.parent / "latest.log", max_lines)
        return removed
