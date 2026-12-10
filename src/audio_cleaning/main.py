"""Uvicorn entry point: `uvicorn audio_cleaning.main:app`."""

import logging

from audio_cleaning.api.app import create_app
from audio_cleaning.config import Settings


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )


settings = Settings()
configure_logging(settings.log_level)
app = create_app(settings)
