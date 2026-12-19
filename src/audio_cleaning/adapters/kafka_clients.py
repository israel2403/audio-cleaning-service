"""confluent-kafka clients shaped as the worker's `Consumer` and `Producer` ports.

The worker logs in with a client certificate (mTLS listener). librdkafka's
SCRAM-SHA-512 is rejected by the platform broker, while certificates work.
"""

import logging
from typing import Any, cast

from confluent_kafka import Consumer as KafkaConsumer
from confluent_kafka import KafkaError, Message, TopicPartition
from confluent_kafka import Producer as KafkaProducer

from audio_cleaning.config import WorkerSettings
from audio_cleaning.worker.runner import KafkaMessage

# librdkafka's own messages go through `logging`, so they come out as JSON log lines.
_client_logger = logging.getLogger("librdkafka")


def _security(settings: WorkerSettings) -> dict[str, Any]:
    if settings.kafka_security_protocol == "PLAINTEXT":
        return {"security.protocol": "PLAINTEXT"}
    return {
        "security.protocol": "SSL",
        "ssl.ca.location": str(settings.kafka_ca_path),
        "ssl.certificate.location": str(settings.kafka_cert_path),
        "ssl.key.location": str(settings.kafka_key_path),
    }


class Consumer:
    def __init__(self, settings: WorkerSettings) -> None:
        self._consumer = KafkaConsumer(
            {
                "bootstrap.servers": settings.kafka_bootstrap,
                "group.id": settings.kafka_group,
                "client.id": "audio-cleaning-worker",
                "enable.auto.commit": False,
                "enable.auto.offset.store": False,
                "auto.offset.reset": "earliest",
                "isolation.level": "read_committed",
                # Above the longest retry pause plus one cleaning.
                "max.poll.interval.ms": 300_000,
                "logger": _client_logger,
                **_security(settings),
            }
        )

    def subscribe(self, topics: list[str]) -> None:
        self._consumer.subscribe(topics)

    def poll(self, timeout: float) -> KafkaMessage | None:
        return self._consumer.poll(timeout)

    def commit(self, *, message: KafkaMessage, asynchronous: bool) -> Any:
        native = cast(Message, message)
        if asynchronous:
            return self._consumer.commit(message=native, asynchronous=True)
        return self._consumer.commit(message=native, asynchronous=False)

    def rewind(self, message: KafkaMessage) -> None:
        topic, partition, offset = (
            message.topic(),
            message.partition(),
            message.offset(),
        )
        if topic is None or partition is None or offset is None:
            return
        self._consumer.seek(TopicPartition(topic, partition, offset))

    def close(self) -> None:
        self._consumer.close()


class Producer:
    def __init__(self, settings: WorkerSettings) -> None:
        self._producer = KafkaProducer(
            {
                "bootstrap.servers": settings.kafka_bootstrap,
                "client.id": "audio-cleaning-worker",
                "enable.idempotence": True,
                "acks": "all",
                "compression.type": "lz4",
                "logger": _client_logger,
                **_security(settings),
            }
        )
        self._errors: list[str] = []

    def produce(
        self, topic: str, key: str | None, value: bytes, headers: dict[str, str]
    ) -> None:
        self._producer.produce(
            topic,
            value=value,
            key=key,
            headers=list(headers.items()),
            on_delivery=self._delivered,
        )

    def flush(self, timeout: float) -> list[str]:
        remaining = self._producer.flush(timeout)
        errors, self._errors = self._errors, []
        if remaining:
            errors.append(f"{remaining} records not delivered in time")
        return errors

    def _delivered(self, error: KafkaError | None, _message: Message) -> None:
        if error is not None:
            self._errors.append(str(error.name()))
