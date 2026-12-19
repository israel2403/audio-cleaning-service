"""Shared builders for the worker tests: events, takes and an in-memory store."""

import hashlib
import json
import uuid
from typing import Any

from audio_cleaning.worker.clean_take import StoredObject
from audio_cleaning.worker.events import TakeStored
from tests.synth import tone_wav

CONTRIBUTION = "0b8e9c3a-2f1d-4f7e-9a51-6c2d8e1f4a70"
EVENT = "5d6f7a8b-1c2d-4e3f-8a9b-0c1d2e3f4a5b"


def take_wav(duration_s: float = 1.0) -> bytes:
    return tone_wav(duration_s)


def take_stored(audio: bytes, number: int = 1) -> TakeStored:
    return TakeStored(EVENT, CONTRIBUTION, number, hashlib.sha256(audio).hexdigest())


def envelope(kind: str = "TakeStored", **data: Any) -> bytes:
    payload: dict[str, Any] = {
        "contributionId": CONTRIBUTION,
        "number": 1,
        "sha256": "a" * 64,
        "style": "NORMAL",
    }
    payload.update(data)
    return json.dumps(
        {
            "eventId": EVENT,
            "type": kind,
            "version": 1,
            "occurredAt": "2026-12-19T00:00:00Z",
            "data": payload,
        }
    ).encode()


class MemoryStore:
    """An `ObjectStore` over a dict; counts writes."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, dict[str, str]]] = {}
        self.puts = 0

    def add(self, bucket: str, key: str, data: bytes) -> None:
        self.objects[(bucket, key)] = (data, {})

    def get(self, bucket: str, key: str) -> bytes | None:
        found = self.objects.get((bucket, key))
        return found[0] if found else None

    def head(self, bucket: str, key: str) -> StoredObject | None:
        found = self.objects.get((bucket, key))
        return StoredObject(dict(found[1])) if found else None

    def put(self, bucket: str, key: str, data: bytes, metadata: dict[str, str]) -> None:
        self.puts += 1
        self.objects[(bucket, key)] = (data, dict(metadata))


def new_id() -> str:
    return str(uuid.uuid4())
