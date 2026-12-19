import threading
from pathlib import Path
from typing import Any

from audio_cleaning.worker.clean_take import TransientError
from audio_cleaning.worker.events import CleanedTake, TakeStored
from audio_cleaning.worker.processor import Processor
from audio_cleaning.worker.runner import Runner
from tests.worker.support import CONTRIBUTION, envelope


class FakeMessage:
    def __init__(self, value: bytes, offset: int = 0, error: Any = None) -> None:
        self._value = value
        self._offset = offset
        self._error = error

    def error(self) -> Any:
        return self._error

    def topic(self) -> str | None:
        return "recording.contributions"

    def partition(self) -> int | None:
        return 0

    def offset(self) -> int | None:
        return self._offset

    def key(self) -> bytes | None:
        return CONTRIBUTION.encode()

    def value(self) -> bytes | None:
        return self._value


class FakeConsumer:
    """Hands out queued messages; stops the runner when they run out."""

    def __init__(
        self, messages: list[FakeMessage | None], stop: threading.Event
    ) -> None:
        self.messages = messages
        self.stop = stop
        self.subscribed: list[str] = []
        self.committed: list[int] = []
        self.rewound: list[int] = []
        self.closed = False

    def subscribe(self, topics: list[str]) -> None:
        self.subscribed = topics

    def poll(self, timeout: float) -> FakeMessage | None:
        if not self.messages:
            self.stop.set()
            return None
        return self.messages.pop(0)

    def commit(self, *, message: FakeMessage, asynchronous: bool) -> None:
        assert asynchronous is False
        self.committed.append(message.offset() or 0)

    def rewind(self, message: FakeMessage) -> None:
        self.rewound.append(message.offset() or 0)

    def close(self) -> None:
        self.closed = True


class FakeProducer:
    def __init__(self, failures: int = 0) -> None:
        self.failures = failures
        self.sent: list[tuple[str, str | None]] = []

    def produce(
        self, topic: str, key: str | None, value: bytes, headers: dict[str, str]
    ) -> None:
        self.sent.append((topic, key))

    def flush(self, timeout: float) -> list[str]:
        if self.failures:
            self.failures -= 1
            return ["_MSG_TIMED_OUT"]
        return []


def clean(take: TakeStored) -> CleanedTake:
    return CleanedTake(take, "cleaned", "k", "e" * 64, "m", "1", 1000, 5.0, 15.0)


def runner(
    tmp_path: Path, messages: list[FakeMessage | None], producer: FakeProducer
) -> tuple[Runner, FakeConsumer, threading.Event]:
    stop = threading.Event()
    consumer = FakeConsumer(messages, stop)
    worker = Runner(
        consumer,
        producer,
        Processor(clean, "audio.cleaned", "audio.cleaned.dlq"),
        "recording.contributions",
        tmp_path / "heartbeat",
        stop,
    )
    return worker, consumer, stop


def test_commits_each_message_after_its_records_are_delivered(tmp_path: Path) -> None:
    producer = FakeProducer()
    worker, consumer, _ = runner(
        tmp_path,
        [
            FakeMessage(envelope(), 0),
            None,
            FakeMessage(envelope("ContributionSubmitted"), 1),
        ],
        producer,
    )

    worker.run()

    assert consumer.subscribed == ["recording.contributions"]
    assert producer.sent == [("audio.cleaned", CONTRIBUTION)]
    assert consumer.committed == [0, 1]
    assert consumer.closed
    assert (tmp_path / "heartbeat").exists()


def test_poll_errors_are_skipped(tmp_path: Path) -> None:
    worker, consumer, _ = runner(
        tmp_path, [FakeMessage(b"", 0, error="_TRANSPORT")], FakeProducer()
    )

    worker.run()

    assert consumer.committed == []


def test_a_failed_delivery_rewinds_without_committing(tmp_path: Path) -> None:
    worker, consumer, stop = runner(tmp_path, [], FakeProducer(failures=1))
    stop.set()  # makes the pause after the failure return at once

    worker.process(FakeMessage(envelope(), 5))

    assert consumer.rewound == [5]
    assert consumer.committed == []


def test_a_retry_rewinds_and_waits(tmp_path: Path) -> None:
    stop = threading.Event()
    consumer = FakeConsumer([], stop)

    def unavailable(take: TakeStored) -> CleanedTake:
        raise TransientError

    worker = Runner(
        consumer,
        FakeProducer(),
        Processor(unavailable, "o", "d"),
        "recording.contributions",
        tmp_path / "heartbeat",
        stop,
    )
    timer = threading.Timer(0.2, stop.set)
    timer.start()
    worker.process(FakeMessage(envelope(), 9))
    timer.cancel()

    assert consumer.rewound == [9]
    assert consumer.committed == []
