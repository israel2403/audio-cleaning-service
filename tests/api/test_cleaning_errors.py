"""POST /v1/cleanings when the request cannot be cleaned.

Every error is a JSON:API document with the code of plan 03.
"""

import uuid
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tests.synth import tone_wav, wav_bytes

SAMPLE_RATE = 48_000
WAV_HEADERS = {"Content-Type": "audio/wav"}


def stereo_wav() -> bytes:
    time = np.arange(SAMPLE_RATE) / SAMPLE_RATE
    samples = (0.5 * np.sin(2 * np.pi * 300 * time)).astype(np.float32)
    return wav_bytes(np.stack([samples, samples], axis=1), SAMPLE_RATE)


TAKE = tone_wav(1.0)
TRUNCATED_TAKE = TAKE[: len(TAKE) // 2]

ERROR_CASES = [
    (
        "json instead of wav",
        {"content_type": "application/json"},
        415,
        "UNSUPPORTED_MEDIA_TYPE",
    ),
    ("no content type", {"content_type": None}, 415, "UNSUPPORTED_MEDIA_TYPE"),
    (
        "float samples",
        {"body": tone_wav(1.0, subtype="FLOAT")},
        422,
        "AUDIO_FORMAT_UNSUPPORTED",
    ),
    ("stereo", {"body": stereo_wav()}, 422, "AUDIO_FORMAT_UNSUPPORTED"),
    (
        "other sample rate",
        {"body": tone_wav(1.0, 22_050)},
        422,
        "AUDIO_FORMAT_UNSUPPORTED",
    ),
    (
        "flac file",
        {"body": tone_wav(1.0, format="FLAC")},
        422,
        "AUDIO_FORMAT_UNSUPPORTED",
    ),
    ("empty body", {"body": b""}, 422, "AUDIO_CORRUPT"),
    ("not a wav", {"body": b"RIFFxxxxWAVE" + b"\0" * 100}, 422, "AUDIO_CORRUPT"),
    ("cut-off file", {"body": TRUNCATED_TAKE}, 422, "AUDIO_CORRUPT"),
    ("too short", {"body": tone_wav(0.2)}, 422, "AUDIO_TOO_SHORT"),
    ("too long", {"body": tone_wav(30.51, 44_100)}, 422, "AUDIO_TOO_LONG"),
    ("unknown method", {"query": "?method=no-such-method"}, 422, "INVALID_VALUE"),
    ("unavailable method", {"query": "?method=deepfilternet3"}, 422, "INVALID_VALUE"),
    (
        "unknown query parameter",
        {"query": "?methods=noisereduce-sg"},
        400,
        "UNSUPPORTED_QUERY_PARAMETER",
    ),
]


@pytest.mark.parametrize(
    ("options", "status", "code"),
    [
        pytest.param(options, status, code, id=name)
        for name, options, status, code in ERROR_CASES
    ],
)
def test_every_rejected_request_gets_its_code(
    client: TestClient, options: dict[str, Any], status: int, code: str
) -> None:
    headers = {"Content-Type": options.get("content_type", "audio/wav")}
    if options.get("content_type", "audio/wav") is None:
        headers = {}

    response = client.post(
        f"/v1/cleanings{options.get('query', '')}",
        content=options.get("body", TAKE),
        headers=headers,
    )

    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/vnd.api+json")
    document = response.json()
    assert set(document) == {"errors", "jsonapi"}
    assert document["jsonapi"] == {"version": "1.1"}
    [error] = document["errors"]
    assert error["code"] == code
    assert error["status"] == str(status)
    assert error["title"]
    assert error["detail"]
    uuid.UUID(error["id"])
    uuid.UUID(response.headers["x-request-id"])


@pytest.mark.parametrize("query", ["?method=no-such-method", "?method=deepfilternet3"])
def test_a_method_that_cannot_be_used_points_at_the_method_parameter(
    client: TestClient, query: str
) -> None:
    response = client.post(f"/v1/cleanings{query}", content=TAKE, headers=WAV_HEADERS)

    assert response.json()["errors"][0]["source"] == {"parameter": "method"}


def test_an_unknown_query_parameter_is_named_in_the_error(client: TestClient) -> None:
    response = client.post(
        "/v1/cleanings?methods=noisereduce-sg", content=TAKE, headers=WAV_HEADERS
    )

    assert response.json()["errors"][0]["source"] == {"parameter": "methods"}
