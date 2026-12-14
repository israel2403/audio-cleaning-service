"""Uvicorn entry point."""

import logging
import sys

import uvicorn

from audio_cleaning.api.app import create_app
from audio_cleaning.config import Settings
from audio_cleaning.observability import JsonLogFormatter


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    logging.basicConfig(level=level.upper(), handlers=[handler])
    logger = logging.getLogger("uvicorn")
    for server_handler in logger.handlers:
        server_handler.setFormatter(JsonLogFormatter())
    # Raw server access logs contain untrusted paths and query strings.
    logging.getLogger("uvicorn.access").disabled = True


settings = Settings()

if __name__ == "__main__":
    uvicorn.run(
        "audio_cleaning.main:app",
        host="0.0.0.0",
        port=8080,
        workers=2,
        access_log=False,
        log_level=settings.log_level.lower(),
        log_config={
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {"json": {"()": JsonLogFormatter}},
            "handlers": {
                "stdout": {
                    "class": "logging.StreamHandler",
                    "stream": "ext://sys.stdout",
                    "formatter": "json",
                }
            },
            "root": {"handlers": ["stdout"], "level": settings.log_level},
        },
    )
else:
    configure_logging(settings.log_level)
    app = create_app(settings)
