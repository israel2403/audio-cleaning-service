from pathlib import Path

from audio_cleaning.adapters.kafka_clients import Consumer, Producer, _security
from audio_cleaning.config import WorkerSettings


def settings(protocol: str = "PLAINTEXT") -> WorkerSettings:
    return WorkerSettings(
        kafka_bootstrap="127.0.0.1:1",
        kafka_security_protocol=protocol,  # type: ignore[arg-type]
        s3_endpoint="http://127.0.0.1:1",
    )


def test_ssl_uses_the_client_certificate_files() -> None:
    assert _security(settings("SSL")) == {
        "security.protocol": "SSL",
        "ssl.ca.location": "/etc/kafka-client/ca.crt",
        "ssl.certificate.location": "/etc/kafka-client/user.crt",
        "ssl.key.location": "/etc/kafka-client/user.key",
    }


def test_undelivered_records_are_reported_by_flush() -> None:
    producer = Producer(settings())
    producer.produce("audio.cleaned", "k", b"{}", {"type": "TakeCleaned"})

    errors = producer.flush(0.2)

    # No broker answers, so the record cannot be acknowledged.
    assert errors


def test_consumer_subscribes_and_closes_without_a_broker() -> None:
    consumer = Consumer(settings())
    consumer.subscribe(["recording.contributions"])

    assert consumer.poll(0.1) is None
    consumer.close()


def test_settings_read_the_s3_credentials_from_files(tmp_path: Path) -> None:
    (tmp_path / "accessKey").write_text("id\n")
    (tmp_path / "secretKey").write_text("secret")
    worker = WorkerSettings(
        kafka_bootstrap="b",
        s3_endpoint="http://s3",
        s3_access_key_path=tmp_path / "accessKey",
        s3_secret_key_path=tmp_path / "secretKey",
        LOG_LEVEL="debug",  # type: ignore[call-arg]
    )

    assert worker.s3_credentials() == ("id", "secret")
    assert worker.log_level == "DEBUG"
