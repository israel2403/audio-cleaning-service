"""The 8 MiB limit is enforced while the body is read."""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from audio_cleaning.adapters.noisereduce_denoiser import NoiseReduceDenoiser
from audio_cleaning.api.app import create_app
from audio_cleaning.api.body import read_limited
from audio_cleaning.config import Settings
from audio_cleaning.domain.errors import CleaningError, ErrorCode
from audio_cleaning.domain.registry import DenoiserRegistry
from tests.synth import harmonic_bursts, wav_bytes, with_white_noise

WAV_HEADERS = {"Content-Type": "audio/wav"}


def take(duration_s: float = 0.3) -> bytes:
    signal, voiced = harmonic_bursts(duration_s, 48_000)
    return wav_bytes(with_white_noise(signal, voiced, 5.0), 48_000)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_stops_reading_at_the_chunk_that_crosses_the_limit() -> None:
    pulled: list[int] = []

    async def chunks():
        for size in (10, 10, 10, 10):
            pulled.append(size)
            yield b"\0" * size

    with pytest.raises(CleaningError) as failure:
        await read_limited(chunks(), 25)

    assert failure.value.code == ErrorCode.REQUEST_TOO_LARGE
    assert pulled == [10, 10, 10]


@pytest.mark.anyio
async def test_a_body_up_to_the_limit_is_returned_whole() -> None:
    async def chunks():
        yield b"\0" * 10
        yield b"\0" * 15

    assert await read_limited(chunks(), 25) == b"\0" * 25


@pytest.mark.anyio
async def test_an_empty_body_is_empty() -> None:
    async def chunks():
        if False:
            yield b""

    assert await read_limited(chunks(), 25) == b""


def test_a_body_over_the_limit_is_too_large() -> None:
    limit = 20_000
    app = create_app(
        Settings(max_bytes=limit), DenoiserRegistry([NoiseReduceDenoiser()])
    )

    with TestClient(app) as client:
        response = client.post("/v1/cleanings", content=take(), headers=WAV_HEADERS)

    assert response.status_code == 413
    document = response.json()
    assert document["errors"][0]["code"] == "REQUEST_TOO_LARGE"
    assert str(limit) in document["errors"][0]["detail"]
    uuid.UUID(response.headers["x-request-id"])


def test_a_body_within_the_limit_is_cleaned() -> None:
    body = take()
    app: FastAPI = create_app(
        Settings(max_bytes=len(body)), DenoiserRegistry([NoiseReduceDenoiser()])
    )

    with TestClient(app) as client:
        response = client.post("/v1/cleanings", content=body, headers=WAV_HEADERS)

    assert response.status_code == 200
