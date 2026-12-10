import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from audio_cleaning.adapters.noisereduce_denoiser import NoiseReduceDenoiser
from audio_cleaning.api.app import create_app
from audio_cleaning.config import Settings
from audio_cleaning.domain.registry import DenoiserRegistry
from tests.fakes import FakeDenoiser

SETTINGS_VARIABLES = ("CLEANING_MAX_BYTES", "CLEANING_DEFAULT_METHOD", "LOG_LEVEL")


@pytest.fixture(autouse=True)
def no_settings_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SETTINGS_VARIABLES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture
def registry() -> DenoiserRegistry:
    """The two methods of the plan, with the model unable to run as on a host
    that has no DeepFilterNet runtime."""
    return DenoiserRegistry(
        [FakeDenoiser("deepfilternet3", available=False), NoiseReduceDenoiser()]
    )


@pytest.fixture
def app(settings: Settings, registry: DenoiserRegistry) -> FastAPI:
    return create_app(settings, registry)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)
