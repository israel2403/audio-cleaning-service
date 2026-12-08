import pytest
from pydantic import ValidationError

from audio_cleaning.config import DEFAULT_MAX_BYTES, Settings


@pytest.fixture(autouse=True)
def no_settings_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CLEANING_MAX_BYTES", "CLEANING_DEFAULT_METHOD", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)


def test_defaults() -> None:
    settings = Settings()

    assert settings.max_bytes == DEFAULT_MAX_BYTES == 8 * 1024 * 1024
    assert settings.default_method is None
    assert settings.log_level == "INFO"


def test_reads_its_three_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLEANING_MAX_BYTES", "1000")
    monkeypatch.setenv("CLEANING_DEFAULT_METHOD", "noisereduce-sg")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = Settings()

    assert settings.max_bytes == 1000
    assert settings.default_method == "noisereduce-sg"
    assert settings.log_level == "DEBUG"


def test_ignores_variables_it_does_not_know(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLEANING_NOT_A_SETTING", "1")

    assert Settings().max_bytes == DEFAULT_MAX_BYTES


def test_rejects_a_size_limit_below_one_byte() -> None:
    with pytest.raises(ValidationError):
        Settings(max_bytes=0)


def test_rejects_an_unknown_log_level() -> None:
    with pytest.raises(ValidationError):
        Settings(log_level="LOUD")


def test_accepts_arguments_by_field_name() -> None:
    assert Settings(max_bytes=10, default_method="noisereduce-sg").max_bytes == 10
