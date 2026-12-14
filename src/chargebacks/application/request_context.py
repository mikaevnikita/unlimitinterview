"""The id of the request being served, so every log line of the request can carry it."""

from contextvars import ContextVar

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
