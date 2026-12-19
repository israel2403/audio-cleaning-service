"""The events the worker reads and writes, as plain data.

Envelopes follow the platform's outbox format:
`{eventId, type, version, occurredAt, data}`, keyed by the contribution id.
"""

import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

TAKE_STORED: Final[str] = "TakeStored"
TAKE_CLEANED: Final[str] = "TakeCleaned"
TAKE_CLEANING_FAILED: Final[str] = "TakeCleaningFailed"

_EVENT_NAMESPACE: Final[uuid.UUID] = uuid.UUID("6f1f4a52-7c55-4b7e-9a5e-0d9d1c8b9a31")
"""Namespace of the worker's derived event ids: replaying a take yields the same id."""

_SHA256: Final[re.Pattern[str]] = re.compile(r"[0-9a-f]{64}")


class InvalidEvent(ValueError):
    """A `TakeStored` event the worker cannot act on (bad envelope or data)."""


@dataclass(frozen=True, slots=True)
class TakeStored:
    """A take recording-service stored: its contribution, number and content hash."""

    event_id: str
    contribution_id: str
    number: int
    sha256: str

    @property
    def original_key(self) -> str:
        """Where recording-service keeps the original (content-addressed)."""
        return f"original/{self.sha256[:2]}/{self.sha256[2:4]}/{self.sha256}.wav"

    def cleaned_key(self, method: str) -> str:
        """Where the copy cleaned by `method` goes: one object per method."""
        return f"{method}/{self.sha256[:2]}/{self.sha256[2:4]}/{self.sha256}.wav"


@dataclass(frozen=True, slots=True)
class CleanedTake:
    """The cleaned copy of a take and what produced it."""

    take: TakeStored
    bucket: str
    key: str
    sha256: str
    method: str
    method_version: str
    duration_ms: int
    snr_before_db: float
    snr_after_db: float

    @property
    def uri(self) -> str:
        return f"s3://{self.bucket}/{self.key}"


def parse_take_stored(value: bytes) -> TakeStored | None:
    """The `TakeStored` event in `value`, or `None` for any other event type.

    Raises `InvalidEvent` when the message is not an envelope or a `TakeStored`
    event lacks valid data. No content of the message is put in the error.
    """
    try:
        envelope = json.loads(value)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidEvent("Message is not JSON") from exc
    if not isinstance(envelope, dict):
        raise InvalidEvent("Message is not an event envelope")
    if envelope.get("type") != TAKE_STORED:
        return None
    if envelope.get("version") != 1:
        raise InvalidEvent("Unsupported TakeStored version")
    data = envelope.get("data")
    if not isinstance(data, dict):
        raise InvalidEvent("TakeStored has no data")
    try:
        event_id = str(uuid.UUID(str(envelope["eventId"])))
        contribution_id = str(uuid.UUID(str(data["contributionId"])))
        number = int(data["number"])
        sha256 = str(data["sha256"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidEvent("TakeStored data is incomplete") from exc
    if number not in (1, 2, 3):
        raise InvalidEvent("Take number out of range")
    if not _SHA256.fullmatch(sha256):
        raise InvalidEvent("Take hash is not a lowercase SHA-256")
    return TakeStored(event_id, contribution_id, number, sha256)


def _envelope(event_id: uuid.UUID, kind: str, data: dict[str, Any]) -> bytes:
    return json.dumps(
        {
            "eventId": str(event_id),
            "type": kind,
            "version": 1,
            "occurredAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "data": data,
        },
        separators=(",", ":"),
    ).encode()


def take_cleaned(cleaned: CleanedTake) -> tuple[str, bytes]:
    """The `TakeCleaned` event for `cleaned`: (key, value).

    Its id is derived from the source event and the method version, so a replay
    publishes the same id and consumers drop the duplicate.
    """
    take = cleaned.take
    event_id = uuid.uuid5(
        _EVENT_NAMESPACE, f"{take.event_id}:{cleaned.method}:{cleaned.method_version}"
    )
    return take.contribution_id, _envelope(
        event_id,
        TAKE_CLEANED,
        {
            "contributionId": take.contribution_id,
            "number": take.number,
            "originalSha256": take.sha256,
            "cleanedUri": cleaned.uri,
            "cleanedSha256": cleaned.sha256,
            "method": cleaned.method,
            "methodVersion": cleaned.method_version,
            "durationMs": cleaned.duration_ms,
            "snrBeforeDb": round(cleaned.snr_before_db, 2),
            "snrAfterDb": round(cleaned.snr_after_db, 2),
        },
    )


@dataclass(frozen=True, slots=True)
class SourcePosition:
    """Where a message was read: enough to find it again in Kafka."""

    topic: str
    partition: int
    offset: int


def cleaning_failed(
    position: SourcePosition,
    key: str | None,
    take: TakeStored | None,
    code: str,
    attempts: int,
) -> tuple[str | None, bytes]:
    """The dead-letter record for a take that could not be cleaned: (key, value).

    It names the failure and where the source message is; the source message itself
    stays in its topic, so nothing from it is copied here but the take's identity.
    """
    event_id = uuid.uuid5(
        _EVENT_NAMESPACE, f"dlq:{position.topic}:{position.partition}:{position.offset}"
    )
    data: dict[str, Any] = {
        "code": code,
        "attempts": attempts,
        "source": {
            "topic": position.topic,
            "partition": position.partition,
            "offset": position.offset,
        },
    }
    if take is not None:
        data.update(
            {
                "sourceEventId": take.event_id,
                "contributionId": take.contribution_id,
                "number": take.number,
                "originalSha256": take.sha256,
            }
        )
    return key, _envelope(event_id, TAKE_CLEANING_FAILED, data)
