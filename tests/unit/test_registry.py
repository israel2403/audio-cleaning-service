import pytest

from audio_cleaning.domain.errors import CleaningError, ErrorCode
from audio_cleaning.domain.registry import DenoiserRegistry
from tests.fakes import FakeDenoiser


@pytest.fixture
def registry() -> DenoiserRegistry:
    return DenoiserRegistry(
        [FakeDenoiser("model", available=False), FakeDenoiser("spectral")]
    )


def test_keeps_denoisers_in_registration_order(registry: DenoiserRegistry) -> None:
    assert [denoiser.name for denoiser in registry.denoisers] == ["model", "spectral"]


def test_refuses_a_second_denoiser_with_the_same_name(
    registry: DenoiserRegistry,
) -> None:
    with pytest.raises(ValueError, match="already registered"):
        registry.register(FakeDenoiser("spectral"))


def test_get_returns_a_registered_available_denoiser(
    registry: DenoiserRegistry,
) -> None:
    assert registry.get("spectral").name == "spectral"


def test_get_rejects_an_unknown_name(registry: DenoiserRegistry) -> None:
    with pytest.raises(CleaningError) as failure:
        registry.get("no-such-method")

    assert failure.value.code == ErrorCode.INVALID_VALUE
    assert failure.value.parameter == "method"


def test_get_rejects_an_unavailable_denoiser(registry: DenoiserRegistry) -> None:
    with pytest.raises(CleaningError) as failure:
        registry.get("model")

    assert failure.value.code == ErrorCode.INVALID_VALUE


def test_default_is_the_first_available_denoiser(registry: DenoiserRegistry) -> None:
    default = registry.default()

    assert default is not None
    assert default.name == "spectral"


@pytest.mark.parametrize("preferred", ["model", "unknown"])
def test_default_falls_back_when_the_preferred_denoiser_cannot_run(
    registry: DenoiserRegistry, preferred: str
) -> None:
    default = registry.default(preferred)

    assert default is not None
    assert default.name == "spectral"


def test_default_is_the_preferred_denoiser_when_it_can_run(
    registry: DenoiserRegistry,
) -> None:
    default = registry.default("spectral")

    assert default is not None
    assert default.name == "spectral"


def test_default_is_none_when_no_denoiser_can_run() -> None:
    registry = DenoiserRegistry([FakeDenoiser("model", available=False)])

    assert registry.default() is None
    assert registry.any_available() is False


def test_any_available_when_a_denoiser_can_run(registry: DenoiserRegistry) -> None:
    assert registry.any_available() is True
