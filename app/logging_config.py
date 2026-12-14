from __future__ import annotations

import contextvars
import copy
import json
import logging
import sys
from datetime import UTC, datetime
from traceback import walk_tb
from types import TracebackType
from typing import Any

request_id_context: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)

_SAFE_CONTEXT_FIELDS = {
    "method",
    "path",
    "status_code",
    "duration_ms",
    "file_name",
    "extension",
    "rows",
    "dataset_id",
    "download_id",
    "expense_id",
    "missing_columns",
    "operation",
    "record_count",
    "error_type",
}


def _code_locations(traceback: TracebackType | None) -> list[str]:
    """Describe where an error happened without repeating any runtime value."""
    return [
        f"{frame.f_code.co_filename}:{line} in {frame.f_code.co_name}"
        for frame, line in walk_tb(traceback)
    ]


class SafeTextFormatter(logging.Formatter):
    """Human-readable logs whose tracebacks omit exception messages.

    Messages can quote transaction descriptions or credentials.
    """

    def format(self, record: logging.LogRecord) -> str:
        record = copy.copy(record)
        record.exc_text = None  # Another handler may have cached the full text.
        return super().format(record)

    def formatException(self, ei: Any) -> str:
        exception_type, _, traceback = ei
        name = exception_type.__name__ if exception_type else "Exception"
        return "\n".join([name, *(f"  {line}" for line in _code_locations(traceback))])


class StructuredFormatter(logging.Formatter):
    """Render stable JSON logs without serializing arbitrary record fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_context.get(),
        }
        for field_name in _SAFE_CONTEXT_FIELDS:
            if hasattr(record, field_name):
                payload[field_name] = getattr(record, field_name)
        if record.exc_info:
            exception_type = record.exc_info[0]
            if exception_type is not None:
                payload["exception_type"] = exception_type.__name__
                payload["exception_location"] = _code_locations(record.exc_info[2])
        return json.dumps(payload, default=str, ensure_ascii=True)


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = request_id_context.get()
        return True


def configure_logging(level: str = "INFO", output_format: str = "json") -> None:
    """Configure application logs for local and deployed environments."""
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    if any(
        isinstance(handler.formatter, (StructuredFormatter, SafeTextFormatter))
        for handler in root_logger.handlers
    ):
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RequestContextFilter())
    if output_format == "json":
        handler.setFormatter(StructuredFormatter())
    else:
        handler.setFormatter(
            SafeTextFormatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
    root_logger.addHandler(handler)
