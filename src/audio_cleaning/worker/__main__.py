"""`python -m audio_cleaning.worker`: run the Kafka worker until SIGTERM."""

import logging
import signal
import sys
import threading
from types import FrameType

from audio_cleaning.adapters.kafka_clients import Consumer, Producer
from audio_cleaning.adapters.s3_store import S3ObjectStore
from audio_cleaning.composition import build_registry
from audio_cleaning.config import WorkerSettings
from audio_cleaning.domain.service import CleaningService
from audio_cleaning.observability import JsonLogFormatter
from audio_cleaning.worker.clean_take import CleanTake
from audio_cleaning.worker.processor import Processor
from audio_cleaning.worker.runner import Runner


def main() -> None:
    settings = WorkerSettings()  # type: ignore[call-arg]  # required values from env
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    logging.basicConfig(level=settings.log_level, handlers=[handler])
    # Library loggers can echo request details; keep them at warnings.
    for name in ("botocore", "boto3", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)

    access_key, secret_key = settings.s3_credentials()
    store = S3ObjectStore.connect(
        settings.s3_endpoint, settings.s3_region, access_key, secret_key
    )
    clean = CleanTake(
        CleaningService(build_registry(), settings.method),
        store,
        settings.originals_bucket,
        settings.cleaned_bucket,
        settings.method,
    )
    stop = threading.Event()

    def request_stop(_signal: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    producer = Producer(settings)
    try:
        Runner(
            Consumer(settings),
            producer,
            Processor(clean, settings.output_topic, settings.dlq_topic),
            settings.source_topic,
            settings.heartbeat_path,
            stop,
        ).run()
    finally:
        producer.flush(10.0)


if __name__ == "__main__":
    main()
