import json

from audio_cleaning.worker.clean_take import PermanentError, TransientError
from audio_cleaning.worker.events import CleanedTake, SourcePosition, TakeStored
from audio_cleaning.worker.processor import (
    MAX_ATTEMPTS,
    Done,
    Message,
    Processor,
    Retry,
)
from tests.worker.support import CONTRIBUTION, envelope

POSITION = SourcePosition("recording.contributions", 1, 7)


def message(value: bytes) -> Message:
    return Message(POSITION, CONTRIBUTION, value)


def copy_of(take: TakeStored) -> CleanedTake:
    return CleanedTake(take, "cleaned", "k", "e" * 64, "m", "1", 1000, 5.0, 15.0)


class Cleaner:
    """Raises the queued errors in turn, then cleans."""

    def __init__(self, *errors: Exception) -> None:
        self.errors = list(errors)
        self.calls = 0

    def __call__(self, take: TakeStored) -> CleanedTake:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return copy_of(take)


def processor(clean: Cleaner, sleeps: list[float] | None = None) -> Processor:
    record = sleeps if sleeps is not None else []
    return Processor(clean, "audio.cleaned", "audio.cleaned.dlq", sleep=record.append)


def only_record(result: Done | Retry) -> tuple[str, dict[str, object], dict[str, str]]:
    assert isinstance(result, Done)
    assert len(result.records) == 1
    record = result.records[0]
    return record.topic, json.loads(record.value), record.headers


def test_a_cleaned_take_is_announced_on_the_output_topic() -> None:
    topic, event, headers = only_record(
        processor(Cleaner()).handle(message(envelope()))
    )

    assert topic == "audio.cleaned"
    assert event["type"] == "TakeCleaned"
    assert headers == {"eventId": event["eventId"], "type": "TakeCleaned"}


def test_other_events_produce_nothing() -> None:
    clean = Cleaner()
    result = processor(clean).handle(message(envelope("ContributionSubmitted")))

    assert result == Done(())
    assert clean.calls == 0


def test_an_invalid_event_is_dead_lettered() -> None:
    topic, event, _ = only_record(processor(Cleaner()).handle(message(b"{]")))

    assert topic == "audio.cleaned.dlq"
    assert event["data"]["code"] == "INVALID_EVENT"  # type: ignore[index]


def test_a_permanent_failure_is_dead_lettered_at_once() -> None:
    clean = Cleaner(PermanentError("AUDIO_CORRUPT"))

    topic, event, _ = only_record(processor(clean).handle(message(envelope())))

    assert topic == "audio.cleaned.dlq"
    assert event["data"]["code"] == "AUDIO_CORRUPT"  # type: ignore[index]
    assert event["data"]["attempts"] == 1  # type: ignore[index]
    assert clean.calls == 1


def test_an_unexpected_error_is_retried_with_backoff() -> None:
    sleeps: list[float] = []
    clean = Cleaner(RuntimeError("boom"), RuntimeError("boom"))

    topic, _, _ = only_record(processor(clean, sleeps).handle(message(envelope())))

    assert topic == "audio.cleaned"
    assert sleeps == [1.0, 4.0]


def test_an_error_that_persists_is_dead_lettered_after_the_last_attempt() -> None:
    clean = Cleaner(*[RuntimeError("boom")] * MAX_ATTEMPTS)

    topic, event, _ = only_record(processor(clean).handle(message(envelope())))

    assert topic == "audio.cleaned.dlq"
    assert event["data"]["code"] == "INTERNAL_ERROR"  # type: ignore[index]
    assert event["data"]["attempts"] == MAX_ATTEMPTS  # type: ignore[index]
    assert clean.calls == MAX_ATTEMPTS


def test_storage_trouble_asks_for_a_retry_with_growing_delays() -> None:
    clean = Cleaner(*[TransientError()] * 8)
    worker = processor(clean)

    delays = [worker.handle(message(envelope())) for _ in range(8)]

    assert all(isinstance(d, Retry) for d in delays)
    assert [d.delay_s for d in delays if isinstance(d, Retry)] == [
        2.0,
        4.0,
        8.0,
        16.0,
        32.0,
        60.0,
        60.0,
        60.0,
    ]
    # Once storage is back, the next delay starts small again.
    assert isinstance(worker.handle(message(envelope())), Done)
    clean.errors = [TransientError()]
    assert worker.handle(message(envelope())) == Retry(2.0)
