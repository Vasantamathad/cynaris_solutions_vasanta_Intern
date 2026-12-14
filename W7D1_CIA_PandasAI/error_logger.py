"""Structured error logging for W7D1 CIA Data Analyst Mode."""

from __future__ import annotations

import json
import logging
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class QueryErrorLogger:
    """Logs failed CSV uploads and PandasAI query errors to both text and JSONL logs."""

    def __init__(self, log_dir: str | Path | None = None) -> None:
        base_dir = Path(log_dir) if log_dir else Path(__file__).resolve().parent / "logs"
        base_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir = base_dir
        self.text_log_path = base_dir / "cia_pandasai.log"
        self.jsonl_log_path = base_dir / "query_errors.jsonl"

        self._logger = logging.getLogger(f"w7d1.cia_pandasai.{id(self)}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        if not self._logger.handlers:
            handler = logging.FileHandler(self.text_log_path, encoding="utf-8")
            formatter = logging.Formatter(
                "%(asctime)s | %(levelname)s | %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%SZ",
            )
            handler.setFormatter(formatter)
            self._logger.addHandler(handler)

    def log_error(
        self,
        *,
        stage: str,
        error_type: str,
        message: str,
        query: str | None = None,
        dataset_name: str | None = None,
        session_id: str | None = None,
        exc: BaseException | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record an error event to cia_pandasai.log and query_errors.jsonl."""
        record: dict[str, Any] = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "stage": stage,
            "error_type": error_type,
            "message": message,
            "query": query,
            "dataset_name": dataset_name,
            "session_id": session_id,
            "extra": extra or {},
        }
        if exc is not None:
            record["exception_class"] = type(exc).__name__
            record["traceback"] = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            )

        self._logger.error(
            "stage=%s error_type=%s dataset=%s query=%r message=%s",
            stage,
            error_type,
            dataset_name,
            query,
            message,
        )
        with self.jsonl_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def read_error_records(self) -> list[dict[str, Any]]:
        """Read all structured error records written to query_errors.jsonl."""
        if not self.jsonl_log_path.exists():
            return []
        records: list[dict[str, Any]] = []
        with self.jsonl_log_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
        return records
