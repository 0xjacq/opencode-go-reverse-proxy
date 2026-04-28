import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .config import LoggingConfig

logger = logging.getLogger(__name__)


class TrafficLogger:
    """Observability: log proxy request/response traffic to JSONL with rotation."""

    def __init__(self, config: LoggingConfig, project_root: Path) -> None:
        self._enabled = config.enabled
        self._log_path = project_root / config.traffic_log
        self._max_size = config.max_size_mb * 1024 * 1024
        self._backup_count = config.backup_count

    def log_success(
        self,
        call_id: str,
        start_time: datetime,
        end_time: datetime,
        cost: float,
        request: dict,
        response: Any,
    ) -> None:
        if not self._enabled:
            return
        try:
            self._rotate_if_needed()
            entry = {
                "event": "success",
                "call_id": call_id,
                "start_time": str(start_time),
                "end_time": str(end_time),
                "cost": cost,
                "request": request,
                "response": self._serialize(response),
            }
            self._write(entry)
        except Exception:
            logger.exception("TrafficLogger: failed to log success event")

    def log_failure(
        self,
        call_id: str,
        start_time: datetime,
        end_time: datetime,
        error: str,
    ) -> None:
        if not self._enabled:
            return
        try:
            self._rotate_if_needed()
            entry = {
                "event": "failure",
                "call_id": call_id,
                "start_time": str(start_time),
                "end_time": str(end_time),
                "error": error,
            }
            self._write(entry)
        except Exception:
            logger.exception("TrafficLogger: failed to log failure event")

    def _write(self, entry: dict) -> None:
        with open(self._log_path, "a") as f:
            f.write(json.dumps(entry) + "\n")

    def _rotate_if_needed(self) -> None:
        if not self._log_path.exists():
            return
        size = self._log_path.stat().st_size
        if size < self._max_size:
            return

        # Rotate: rename current file, remove old backups.
        for i in range(self._backup_count - 1, 0, -1):
            old = Path(f"{self._log_path}.{i}")
            new = Path(f"{self._log_path}.{i + 1}")
            if old.exists():
                old.rename(new)
        backup = Path(f"{self._log_path}.1")
        self._log_path.rename(backup)

    @staticmethod
    def _serialize(obj: Any) -> Any:
        if hasattr(obj, "model_dump"):
            return obj.model_dump()
        elif hasattr(obj, "dict"):
            return obj.dict()
        return str(obj)

    @property
    def disabled(self) -> bool:
        return not self._enabled
