"""GET /v1/methods and the two health endpoints."""

import pytest
from fastapi.testclient import TestClient

from audio_cleaning.api.app import create_app
from audio_cleaning.config import Settings
from audio_cleaning.domain.registry import DenoiserRegistry
from tests.fakes import FakeDenoiser
from tests.synth import tone_wav


def test_methods_lists_every_method_with_its_version_and_availability(
    client: TestClient,
) -> None:
    response = client.get("/v1/methods")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.api+json")
    [model, spectral] = response.json()["data"]
    assert model == {
        "type": "methods",
        "id": "deepfilternet3",
        "attributes": {"version": "1.0.0", "available": False},
    }
    assert spectral["type"] == "methods"
    assert spectral["id"] == "noisereduce-sg"
    assert "non-stationary-prop-decrease-0.9" in spectral["attributes"]["version"]
    assert spectral["attributes"]["available"] is True
    assert response.json()["jsonapi"] == {"version": "1.1"}


def test_live_says_the_process_answers(client: TestClient) -> None:
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_once_a_method_can_run(client: TestClient) -> None:
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.fixture
def client_without_methods() -> TestClient:
    registry = DenoiserRegistry([FakeDenoiser("model", available=False)])
    return TestClient(create_app(Settings(), registry))


def test_not_ready_while_no_method_can_run(client_without_methods: TestClient) -> None:
    response = client_without_methods.get("/health/ready")

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/vnd.api+json")
    assert response.json()["errors"][0]["code"] == "SERVICE_UNAVAILABLE"


def test_cleaning_without_any_method_is_unavailable(
    client_without_methods: TestClient,
) -> None:
    response = client_without_methods.post(
        "/v1/cleanings", content=tone_wav(1.0), headers={"Content-Type": "audio/wav"}
    )

    assert response.status_code == 503
    assert response.json()["errors"][0]["code"] == "SERVICE_UNAVAILABLE"


def test_the_configured_default_method_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLEANING_DEFAULT_METHOD", "spectral")
    registry = DenoiserRegistry(
        [FakeDenoiser("model"), FakeDenoiser("spectral", version="9.9")]
    )

    with TestClient(create_app(Settings(), registry)) as client:
        response = client.post(
            "/v1/cleanings",
            content=tone_wav(1.0),
            headers={"Content-Type": "audio/wav"},
        )

    assert response.status_code == 200
    assert response.headers["x-method"] == "spectral"
    assert response.headers["x-method-version"] == "9.9"
