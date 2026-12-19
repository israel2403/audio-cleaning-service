"""What to do with one Kafka message, independent of the Kafka client."""

import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Final

from audio_cleaning.domain.errors import ErrorCode
from audio_cleaning.worker.clean_take import PermanentError, TransientError
from audio_cleaning.worker.events import (
    TAKE_CLEANED,
    TAKE_CLEANING_FAILED,
    CleanedTake,
    InvalidEvent,
    SourcePosition,
    TakeStored,
    cleaning_failed,
    parse_take_stored,
    take_cleaned,
)

_logger = logging.getLogger(__name__)

MAX_ATTEMPTS: Final[int] = 3
"""Attempts for an unexpected error before the take goes to the dead-letter topic."""

INVALID_EVENT: Final[str] = "INVALID_EVENT"


@dataclass(frozen=True, slots=True)
class Message:
    position: SourcePosition
    key: str | None
    value: bytes


@dataclass(frozen=True, slots=True)
class Outbound:
    topic: str
    key: str | None
    value: bytes
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Done:
    """The message is handled once these records are written; then commit it."""

    records: Sequence[Outbound]


@dataclass(frozen=True, slots=True)
class Retry:
    """Storage or broker trouble: read the same message again after `delay_s`."""

    delay_s: float


class Processor:
    """Turns a `recording.contributions` message into the records to write.

    - Not a `TakeStored` event: nothing to write.
    - Cleaned: one `TakeCleaned` record for the output topic.
    - Invalid event, or a take that can never be cleaned (corrupt, wrong format,
      missing original): one `TakeCleaningFailed` record for the dead-letter topic.
    - Unexpected error: retried, then dead-lettered after `MAX_ATTEMPTS`.
    - Transient error (storage unreachable): `Retry`, without counting attempts, so an
      outage does not dead-letter every take.
    """

    def __init__(
        self,
        clean: Callable[[TakeStored], CleanedTake],
        output_topic: str,
        dlq_topic: str,
        *,
        sleep: Callable[[float], None] = time.sleep,
        backoff_s: Sequence[float] = (1.0, 4.0),
        max_retry_delay_s: float = 60.0,
    ) -> None:
        self._clean = clean
        self._output = output_topic
        self._dlq = dlq_topic
        self._sleep = sleep
        self._backoff = backoff_s
        self._max_delay = max_retry_delay_s
        self._transient_streak = 0

    def handle(self, message: Message) -> Done | Retry:
        try:
            take = parse_take_stored(message.value)
        except InvalidEvent:
            _logger.warning(
                "Invalid TakeStored event: partition=%s offset=%s",
                message.position.partition,
                message.position.offset,
            )
            return self._dead_letter(message, None, INVALID_EVENT, 1)
        if take is None:
            return Done(())
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                cleaned = self._clean(take)
            except TransientError:
                return self._retry(take)
            except PermanentError as exc:
                _logger.warning(
                    "Take cannot be cleaned: contribution=%s take=%s code=%s",
                    take.contribution_id,
                    take.number,
                    exc.code,
                )
                return self._dead_letter(message, take, exc.code, attempt)
            except Exception:
                _logger.warning(
                    "Take cleaning failed: contribution=%s take=%s attempt=%s",
                    take.contribution_id,
                    take.number,
                    attempt,
                )
                if attempt < MAX_ATTEMPTS:
                    self._sleep(self._backoff[min(attempt - 1, len(self._backoff) - 1)])
                continue
            self._transient_streak = 0
            _logger.info(
                "Take cleaned: contribution=%s take=%s method=%s snr_before=%.1f "
                "snr_after=%.1f",
                take.contribution_id,
                take.number,
                cleaned.method,
                cleaned.snr_before_db,
                cleaned.snr_after_db,
            )
            key, value = take_cleaned(cleaned)
            return Done(
                (Outbound(self._output, key, value, _headers(value, TAKE_CLEANED)),)
            )
        return self._dead_letter(message, take, ErrorCode.INTERNAL_ERROR, MAX_ATTEMPTS)

    def _retry(self, take: TakeStored) -> Retry:
        self._transient_streak += 1
        delay = min(self._max_delay, 2.0 ** min(self._transient_streak, 6))
        _logger.warning(
            "Storage unavailable, will retry: contribution=%s take=%s in=%.0fs",
            take.contribution_id,
            take.number,
            delay,
        )
        return Retry(delay)

    def _dead_letter(
        self, message: Message, take: TakeStored | None, code: str, attempts: int
    ) -> Done:
        self._transient_streak = 0
        key, value = cleaning_failed(
            message.position, message.key, take, str(code), attempts
        )
        return Done(
            (Outbound(self._dlq, key, value, _headers(value, TAKE_CLEANING_FAILED)),)
        )


def _headers(value: bytes, kind: str) -> dict[str, str]:
    # Same headers as the platform's outbox relays: eventId and type.
    return {"eventId": str(json.loads(value)["eventId"]), "type": kind}
