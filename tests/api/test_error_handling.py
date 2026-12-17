"""Failures no endpoint expects, and requests to something that does not exist."""

import json
import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from audio_cleaning.api.app import create_app
from audio_cleaning.config import Settings
from audio_cleaning.domain.registry import DenoiserRegistry
from audio_cleaning.observability import JsonLogFormatter
from tests.fakes import FakeDenoiser
from tests.synth import tone_wav

WAV_HEADERS = {"Content-Type": "audio/wav"}


@pytest.fixture
def client_with_a_broken_method() -> TestClient:
    broken = FakeDenoiser("broken", error=RuntimeError("a denoiser bug"))
    app = create_app(Settings(), DenoiserRegistry([broken]))
    return TestClient(app, raise_server_exceptions=False)


def test_an_unexpected_failure_is_an_internal_error_with_only_an_error_id(
    client_with_a_broken_method: TestClient,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(caplog.handler, "formatter", JsonLogFormatter())
    with caplog.at_level(logging.ERROR, logger="audio_cleaning.api.app"):
        response = client_with_a_broken_method.post(
            "/v1/cleanings", content=tone_wav(1.0), headers=WAV_HEADERS
        )

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/vnd.api+json")
    [error] = response.json()["errors"]
    assert set(error) == {"id", "status", "code", "title"}
    assert error["code"] == "INTERNAL_ERROR"
    assert error["status"] == "500"
    assert "a denoiser bug" not in response.text
    request_id = response.headers["x-request-id"]
    uuid.UUID(request_id)
    [line] = [json.loads(line) for line in caplog.text.splitlines()]
    assert line["request"]["id"] == request_id
    assert error["id"] in line["message"]
    assert "a denoiser bug" not in caplog.text


def test_unknown_paths_are_not_found(client: TestClient) -> None:
    response = client.get("/v1/cleanings/nope")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/vnd.api+json")
    assert response.json()["errors"][0]["code"] == "RESOURCE_NOT_FOUND"


def test_wrong_http_methods_are_not_allowed(client: TestClient) -> None:
    response = client.get("/v1/cleanings")

    assert response.status_code == 405
    assert "POST" in response.headers["allow"]
    assert response.json()["errors"][0]["code"] == "METHOD_NOT_ALLOWED"
    assert response.headers["content-type"].startswith("application/vnd.api+json")


def test_health_endpoints_reject_other_methods(client: TestClient) -> None:
    response = client.post("/health/live")

    assert response.status_code == 405
    assert response.json()["errors"][0]["code"] == "METHOD_NOT_ALLOWED"
