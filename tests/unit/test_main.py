import importlib
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_the_entry_point_builds_the_application(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("CLEANING_MAX_BYTES", "123456")

    module = importlib.import_module("audio_cleaning.main")

    assert module.app.title == "audio-cleaning-service"
    assert isinstance(module.app, FastAPI)
    assert module.settings.max_bytes == 123456
    assert module.settings.log_level == "DEBUG"


def test_configure_logging_accepts_every_level_name() -> None:
    module = importlib.import_module("audio_cleaning.main")

    for level in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        module.configure_logging(level)


def test_the_application_serves_the_documented_paths() -> None:
    module = importlib.import_module("audio_cleaning.main")
    client = TestClient(module.app)

    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    assert client.get("/v1/methods").status_code == 200
    assert (
        client.post(
            "/v1/cleanings", content=b"", headers={"Content-Type": "audio/wav"}
        ).status_code
        == 422
    )


def test_root_logger_is_left_to_the_server() -> None:
    """`configure_logging` installs a handler only when the process has none yet,
    so Uvicorn's own logging setup stays in charge."""
    module = importlib.import_module("audio_cleaning.main")

    before = list(logging.getLogger().handlers)
    module.configure_logging("info")

    assert list(logging.getLogger().handlers) == before
