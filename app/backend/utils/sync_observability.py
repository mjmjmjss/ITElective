"""Helpers shared by recurring synchronization tasks."""

from __future__ import annotations

import time
from datetime import datetime, timezone


def utc_timestamp() -> str:
    """Return a timezone-aware UTC timestamp for sync status fields."""
    return datetime.now(timezone.utc).isoformat()


def retry_delay_seconds(failure_count: int) -> float:
    """Bound polling retry backoff while leaving recurring reads retryable."""
    exponent = min(max(failure_count - 1, 0), 5)
    return min(60.0, 2.5 * (2**exponent))


def elapsed_milliseconds(started_at: float) -> int:
    """Return elapsed wall-clock duration in milliseconds."""
    return int((time.monotonic() - started_at) * 1000)
