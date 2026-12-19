"""Settings, read from environment variables."""

from pathlib import Path
from typing import Final, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MAX_BYTES: Final[int] = 8 * 1024 * 1024
"""The upload limit of recording-service; larger requests never reach this service."""

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """`CLEANING_MAX_BYTES`, `CLEANING_DEFAULT_METHOD` and `LOG_LEVEL`."""

    model_config = SettingsConfigDict(
        env_prefix="CLEANING_", populate_by_name=True, extra="ignore"
    )

    max_bytes: int = Field(default=DEFAULT_MAX_BYTES, ge=1)
    """Largest request body accepted, in bytes. Above it the API answers 413."""

    default_method: str | None = None
    """Method used when a request names none. Unset means the first available one."""

    log_level: LogLevel = Field(default="INFO", validation_alias="LOG_LEVEL")
    """Level of the service's own log records."""

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_case(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value


class WorkerSettings(BaseSettings):
    """The Kafka worker's settings (`CLEANING_WORKER_*`).

    Credentials are never environment values: the S3 key pair and the Kafka client
    certificate are read from mounted Secret files.
    """

    model_config = SettingsConfigDict(env_prefix="CLEANING_WORKER_", extra="ignore")

    kafka_bootstrap: str
    kafka_security_protocol: Literal["SSL", "PLAINTEXT"] = "SSL"
    """PLAINTEXT only for local tests against a throwaway broker."""
    kafka_ca_path: Path = Path("/etc/kafka-client/ca.crt")
    kafka_cert_path: Path = Path("/etc/kafka-client/user.crt")
    kafka_key_path: Path = Path("/etc/kafka-client/user.key")
    kafka_group: str = "audio-cleaning"
    source_topic: str = "recording.contributions"
    output_topic: str = "audio.cleaned"
    dlq_topic: str = "audio.cleaned.dlq"

    s3_endpoint: str
    s3_region: str = "us-east-1"
    s3_access_key_path: Path = Path("/etc/s3-client/accessKey")
    s3_secret_key_path: Path = Path("/etc/s3-client/secretKey")
    originals_bucket: str = "recordings"
    cleaned_bucket: str = "cleaned"

    method: str | None = None
    """Cleaning method; unset means the first available one (see `composition`)."""

    heartbeat_path: Path = Path("/tmp/worker-heartbeat")
    """Touched on every loop turn; the liveness probe checks its age."""

    log_level: LogLevel = Field(default="INFO", validation_alias="LOG_LEVEL")

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_case(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    def s3_credentials(self) -> tuple[str, str]:
        return (
            self.s3_access_key_path.read_text().strip(),
            self.s3_secret_key_path.read_text().strip(),
        )
