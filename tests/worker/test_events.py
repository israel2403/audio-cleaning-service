import json

import pytest

from audio_cleaning.worker.events import (
    CleanedTake,
    InvalidEvent,
    SourcePosition,
    TakeStored,
    cleaning_failed,
    parse_take_stored,
    take_cleaned,
)
from tests.worker.support import CONTRIBUTION, EVENT, envelope

HASH = "ab" + "c" * 62


def test_reads_a_take_stored_event() -> None:
    take = parse_take_stored(envelope(sha256=HASH, number=2))

    assert take == TakeStored(EVENT, CONTRIBUTION, 2, HASH)
    assert take.original_key == f"original/ab/cc/{HASH}.wav"
    assert take.cleaned_key("noisereduce-sg") == f"noisereduce-sg/ab/cc/{HASH}.wav"


@pytest.mark.parametrize(
    "kind", ["ContributionAnnounced", "ContributionSubmitted", "ContributionDeleted"]
)
def test_other_event_types_are_skipped(kind: str) -> None:
    assert parse_take_stored(envelope(kind)) is None


@pytest.mark.parametrize(
    "value",
    [
        b"not json",
        b"\xff\xfe",
        b"[1, 2]",
        envelope(sha256="A" * 64),
        envelope(sha256="short"),
        envelope(number=4),
        envelope(number="x"),
        envelope(contributionId="not-a-uuid"),
        json.dumps({"eventId": EVENT, "type": "TakeStored", "version": 2}).encode(),
        json.dumps({"eventId": EVENT, "type": "TakeStored", "version": 1}).encode(),
    ],
)
def test_invalid_take_stored_events_are_rejected(value: bytes) -> None:
    with pytest.raises(InvalidEvent):
        parse_take_stored(value)


def cleaned(version: str = "1.0") -> CleanedTake:
    return CleanedTake(
        take=TakeStored(EVENT, CONTRIBUTION, 1, HASH),
        bucket="cleaned",
        key=f"noisereduce-sg/ab/cc/{HASH}.wav",
        sha256="d" * 64,
        method="noisereduce-sg",
        method_version=version,
        duration_ms=1000,
        snr_before_db=12.345,
        snr_after_db=20.0,
    )


def test_take_cleaned_names_the_copy_and_is_keyed_by_contribution() -> None:
    key, value = take_cleaned(cleaned())
    event = json.loads(value)

    assert key == CONTRIBUTION
    assert event["type"] == "TakeCleaned"
    assert event["version"] == 1
    assert event["data"] == {
        "contributionId": CONTRIBUTION,
        "number": 1,
        "originalSha256": HASH,
        "cleanedUri": f"s3://cleaned/noisereduce-sg/ab/cc/{HASH}.wav",
        "cleanedSha256": "d" * 64,
        "method": "noisereduce-sg",
        "methodVersion": "1.0",
        "durationMs": 1000,
        "snrBeforeDb": 12.35,
        "snrAfterDb": 20.0,
    }


def test_take_cleaned_ids_are_stable_per_source_event_and_method_version() -> None:
    first = json.loads(take_cleaned(cleaned())[1])["eventId"]
    again = json.loads(take_cleaned(cleaned())[1])["eventId"]
    newer = json.loads(take_cleaned(cleaned("2.0"))[1])["eventId"]

    assert first == again
    assert first != newer


def test_dead_letter_names_the_failure_and_the_source_message() -> None:
    position = SourcePosition("recording.contributions", 3, 42)
    key, value = cleaning_failed(
        position,
        CONTRIBUTION,
        TakeStored(EVENT, CONTRIBUTION, 2, HASH),
        "AUDIO_CORRUPT",
        1,
    )
    event = json.loads(value)

    assert key == CONTRIBUTION
    assert event["type"] == "TakeCleaningFailed"
    assert event["data"] == {
        "code": "AUDIO_CORRUPT",
        "attempts": 1,
        "source": {"topic": "recording.contributions", "partition": 3, "offset": 42},
        "sourceEventId": EVENT,
        "contributionId": CONTRIBUTION,
        "number": 2,
        "originalSha256": HASH,
    }


def test_dead_letter_without_a_readable_take_has_only_the_position() -> None:
    _, value = cleaning_failed(
        SourcePosition("t", 0, 1), None, None, "INVALID_EVENT", 1
    )

    assert set(json.loads(value)["data"]) == {"code", "attempts", "source"}
