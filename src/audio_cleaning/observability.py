"""Structured log output and request-local context."""

import json
import logging
import os
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_context: ContextVar[str | None] = ContextVar("request_id", default=None)


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        event: dict[str, str | dict[str, str]] = {
            "@timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "log": {"level": record.levelname},
            "message": record.getMessage(),
            "service": {
                "name": "audio-cleaning-service",
                "environment": os.getenv("LOG_ENVIRONMENT", "local"),
            },
        }
        request_id = request_id_context.get()
        if request_id is not None:
            event["request"] = {"id": request_id}
        # Do not serialize exception messages or stack traces from library failures.
        return json.dumps(event)
