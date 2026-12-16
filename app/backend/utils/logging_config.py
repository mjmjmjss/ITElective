"""Structured application logging for local and hosted Reflex deployments."""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any

_REDACTIONS = (
    re.compile(r"(?i)([?&]key=)[^&\s]+"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*"),
    re.compile(
        r"(?i)((?:password|idToken|refreshToken|access_token|api_key)"
        r"\s*[=:]\s*['\"]?)[^'\"\s,&}]+"
    ),
)
_STRUCTURED_FIELDS = (
    "event",
    "operation",
    "operation_id",
    "status_code",
    "duration_ms",
    "attempt",
    "retry_after_seconds",
    "success_count",
    "failure_count",
    "sync_status",
    "error_type",
)


def _redact(value: str) -> str:
    for pattern in _REDACTIONS:
        value = pattern.sub(r"\1[REDACTED]", value)
    return value


class JsonLogFormatter(logging.Formatter):
    """Emit one structured JSON record per line, suitable for cloud log capture."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact(record.getMessage()),
        }
        for field in _STRUCTURED_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = _redact(str(value)) if isinstance(value, str) else value
        if record.exc_info:
            payload["exception"] = _redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=True, default=str)


def configure_logging() -> None:
    """Configure application logs on stdout so hosting platforms can collect them."""
    level_name = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    if not isinstance(level, int):
        level = logging.INFO

    logger = logging.getLogger("app")
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
