"""Settings, read from environment variables."""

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
