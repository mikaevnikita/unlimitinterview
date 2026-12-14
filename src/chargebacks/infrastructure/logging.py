"""Structured log lines: one key=value line per event, UTC time first.

The event name is the log message; extra fields come from ``logger.info("event", extra={...})``.
Values with spaces or quotes are quoted. No personal data may be passed as a field (INV-6).
"""

import logging
import sys
from datetime import UTC, datetime

from chargebacks.application.request_context import request_id

_STANDARD = frozenset(vars(logging.makeLogRecord({})).keys()) | {
    "message",
    "asctime",
    "color_message",
}


def _quote(value: object) -> str:
    text = str(value)
    if text == "" or any(ch in text for ch in ' "=\n\r\t'):
        escaped = (
            text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
        )
        return f'"{escaped}"'
    return text


class RequestIdFilter(logging.Filter):
    """Adds the id of the request being served to records that have none."""

    def filter(self, record: logging.LogRecord) -> bool:
        current = request_id.get()
        if current is not None and not hasattr(record, "request_id"):
            record.request_id = current
        return True


class _DropTraceback(logging.Filter):
    """Drops uvicorn's copy of a failed start-up's traceback; the app logged the cause once."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not record.getMessage().startswith("Traceback (most recent call last)")


class KeyValueFormatter(logging.Formatter):
    """Formats a record as ``ts=<utc iso> level=<LEVEL> event=<message> key=value ...``."""

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds")
        parts = [f"ts={ts}", f"level={record.levelname}", f"event={_quote(record.getMessage())}"]
        for key, value in vars(record).items():
            if key not in _STANDARD and not key.startswith("_"):
                parts.append(f"{key}={_quote(value)}")
        return " ".join(parts)


def configure_logging(level: int = logging.INFO) -> None:
    """Send every log line of the process to stderr in the key=value format."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(KeyValueFormatter())
    handler.addFilter(RequestIdFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # uvicorn sets up its own handlers and format: send its lines through the root handler, and
    # drop its access log (the ``request`` line of the app already covers every request).
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    logging.getLogger("uvicorn.error").addFilter(_DropTraceback())
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
