"""POST /v1/cleanings when everything goes well."""

import uuid

import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray

from audio_cleaning.adapters.wav_io import decode_wav
from tests.synth import harmonic_bursts, wav_bytes, with_white_noise

CAPTURE_RATES = [44_100, 48_000]
WAV_HEADERS = {"Content-Type": "audio/wav"}


def noisy_wav(duration_s: float, sample_rate: int) -> tuple[bytes, NDArray[np.float32]]:
    signal, voiced = harmonic_bursts(duration_s, sample_rate)
    noisy = with_white_noise(signal, voiced, 5.0)
    return wav_bytes(noisy, sample_rate), noisy


@pytest.mark.parametrize("sample_rate", CAPTURE_RATES)
def test_returns_the_cleaned_wav_with_the_metrics_in_headers(
    client: TestClient, sample_rate: int
) -> None:
    body, noisy = noisy_wav(1.0, sample_rate)

    response = client.post("/v1/cleanings", content=body, headers=WAV_HEADERS)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/wav")
    cleaned = decode_wav(response.content)
    assert cleaned.sample_rate == sample_rate
    assert abs(cleaned.num_frames - noisy.shape[0]) <= 1
    assert response.headers["x-method"] == "noisereduce-sg"
    assert "non-stationary-prop-decrease-0.9" in response.headers["x-method-version"]
    before = float(response.headers["x-snr-before-db"])
    after = float(response.headers["x-snr-after-db"])
    assert after > before
    uuid.UUID(response.headers["x-request-id"])


def test_the_shortest_take_is_cleaned_too(client: TestClient) -> None:
    body, _ = noisy_wav(0.3, 48_000)

    response = client.post("/v1/cleanings", content=body, headers=WAV_HEADERS)

    assert response.status_code == 200


def test_the_named_method_is_used(client: TestClient) -> None:
    body, _ = noisy_wav(1.0, 48_000)

    response = client.post(
        "/v1/cleanings?method=noisereduce-sg", content=body, headers=WAV_HEADERS
    )

    assert response.status_code == 200
    assert response.headers["x-method"] == "noisereduce-sg"


def test_parameters_on_the_content_type_are_ignored(client: TestClient) -> None:
    body, _ = noisy_wav(1.0, 48_000)

    response = client.post(
        "/v1/cleanings",
        content=body,
        headers={"Content-Type": "audio/wav; charset=binary"},
    )

    assert response.status_code == 200


def test_echoes_a_well_formed_request_id(client: TestClient) -> None:
    body, _ = noisy_wav(1.0, 48_000)

    response = client.post(
        "/v1/cleanings",
        content=body,
        headers={**WAV_HEADERS, "X-Request-Id": "rec-7f3a.take-2"},
    )

    assert response.headers["x-request-id"] == "rec-7f3a.take-2"


def test_replaces_a_request_id_it_cannot_echo(client: TestClient) -> None:
    body, _ = noisy_wav(1.0, 48_000)

    response = client.post(
        "/v1/cleanings",
        content=body,
        headers={**WAV_HEADERS, "X-Request-Id": "not an id, it has spaces"},
    )

    assert response.headers["x-request-id"] != "not an id, it has spaces"
    uuid.UUID(response.headers["x-request-id"])
