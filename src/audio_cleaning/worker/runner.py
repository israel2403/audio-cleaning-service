"""The consume → clean → produce → commit loop over a Kafka client.

At-least-once: a message's offset is committed only after every record it produced
was acknowledged by the broker. Records carry deterministic event ids, so a replay
after a crash is dropped as a duplicate by the consumers.
"""

import logging
import threading
import time
from pathlib import Path
from typing import Any, Protocol

from audio_cleaning.worker.events import SourcePosition
from audio_cleaning.worker.processor import Done, Message, Processor, Retry

_logger = logging.getLogger(__name__)


class KafkaMessage(Protocol):
    def error(self) -> Any: ...
    def topic(self) -> str | None: ...
    def partition(self) -> int | None: ...
    def offset(self) -> int | None: ...
    def key(self) -> bytes | None: ...
    def value(self) -> bytes | None: ...


class Consumer(Protocol):
    def subscribe(self, topics: list[str]) -> None: ...
    def poll(self, timeout: float) -> KafkaMessage | None: ...
    def commit(self, *, message: KafkaMessage, asynchronous: bool) -> Any: ...
    def rewind(self, message: KafkaMessage) -> None: ...
    def close(self) -> None: ...


class Producer(Protocol):
    def produce(
        self, topic: str, key: str | None, value: bytes, headers: dict[str, str]
    ) -> None: ...

    def flush(self, timeout: float) -> list[str]:
        """Wait for delivery; returns the errors of records that were not delivered."""
        ...


class Runner:
    def __init__(
        self,
        consumer: Consumer,
        producer: Producer,
        processor: Processor,
        source_topic: str,
        heartbeat: Path,
        stop: threading.Event,
        flush_timeout_s: float = 30.0,
    ) -> None:
        self._consumer = consumer
        self._producer = producer
        self._processor = processor
        self._source = source_topic
        self._heartbeat = heartbeat
        self._stop = stop
        self._flush_timeout = flush_timeout_s

    def run(self) -> None:
        self._consumer.subscribe([self._source])
        _logger.info("Worker started: topic=%s", self._source)
        try:
            while not self._stop.is_set():
                self._beat()
                message = self._consumer.poll(1.0)
                if message is None:
                    continue
                if message.error() is not None:
                    _logger.warning("Kafka poll error: %s", message.error())
                    continue
                self.process(message)
        finally:
            self._consumer.close()
            _logger.info("Worker stopped")

    def process(self, message: KafkaMessage) -> None:
        result = self._processor.handle(_to_message(message))
        if isinstance(result, Retry):
            self._consumer.rewind(message)
            self._pause(result.delay_s)
            return
        if not self._write(result):
            self._consumer.rewind(message)
            self._pause(5.0)
            return
        self._consumer.commit(message=message, asynchronous=False)

    def _write(self, done: Done) -> bool:
        if not done.records:
            return True
        for record in done.records:
            self._producer.produce(
                record.topic, record.key, record.value, record.headers
            )
        errors = self._producer.flush(self._flush_timeout)
        if errors:
            _logger.warning("Kafka delivery failed, will retry: errors=%s", len(errors))
            return False
        return True

    def _pause(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while not self._stop.is_set():
            self._beat()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            self._stop.wait(min(remaining, 5.0))

    def _beat(self) -> None:
        self._heartbeat.touch()


def _to_message(message: KafkaMessage) -> Message:
    key = message.key()
    return Message(
        SourcePosition(
            topic=message.topic() or "",
            partition=message.partition() or 0,
            offset=message.offset() or 0,
        ),
        key.decode("utf-8", errors="replace") if key is not None else None,
        message.value() or b"",
    )
