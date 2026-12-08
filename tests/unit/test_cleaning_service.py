import numpy as np
import pytest

from audio_cleaning.domain.audio import AudioClip
from audio_cleaning.domain.errors import CleaningError, ErrorCode
from audio_cleaning.domain.metrics import estimate_snr_db
from audio_cleaning.domain.registry import DenoiserRegistry
from audio_cleaning.domain.service import CleaningService
from tests.fakes import FakeDenoiser
from tests.synth import harmonic_bursts, with_white_noise

SAMPLE_RATE = 48_000


def noisy_take(duration_s: float = 1.0) -> AudioClip:
    signal, voiced = harmonic_bursts(duration_s, SAMPLE_RATE)
    return AudioClip(with_white_noise(signal, voiced, 5.0), SAMPLE_RATE)


def test_clean_uses_the_requested_method_and_measures_both_clips() -> None:
    spectral = FakeDenoiser("spectral", version="2.0", gain=0.5)
    service = CleaningService(DenoiserRegistry([FakeDenoiser("model"), spectral]))
    clip = noisy_take()

    result = service.clean(clip, "spectral")

    assert result.method == "spectral"
    assert result.method_version == "2.0"
    np.testing.assert_array_equal(result.clip.samples, clip.samples * 0.5)
    assert result.clip.sample_rate == SAMPLE_RATE
    assert result.snr_before_db == pytest.approx(estimate_snr_db(clip))
    assert result.snr_after_db == pytest.approx(estimate_snr_db(result.clip))


def test_clean_scales_nothing_but_the_samples_and_keeps_the_estimate() -> None:
    """Halving a clip leaves its SNR alone: the estimate is a ratio."""
    service = CleaningService(DenoiserRegistry([FakeDenoiser(gain=0.5)]))
    clip = noisy_take()

    result = service.clean(clip)

    assert result.snr_after_db == pytest.approx(result.snr_before_db)


def test_clean_uses_the_first_available_method_when_none_is_named() -> None:
    service = CleaningService(
        DenoiserRegistry(
            [FakeDenoiser("model", available=False), FakeDenoiser("spectral")]
        )
    )

    assert service.clean(noisy_take()).method == "spectral"


def test_clean_honours_the_configured_default_method() -> None:
    service = CleaningService(
        DenoiserRegistry([FakeDenoiser("model"), FakeDenoiser("spectral")]),
        default_method="spectral",
    )

    assert service.clean(noisy_take()).method == "spectral"


def test_clean_rejects_an_unknown_method_without_denoising() -> None:
    denoiser = FakeDenoiser()
    service = CleaningService(DenoiserRegistry([denoiser]))

    with pytest.raises(CleaningError) as failure:
        service.clean(noisy_take(), "no-such-method")

    assert failure.value.code == ErrorCode.INVALID_VALUE
    assert denoiser.calls == 0


@pytest.mark.parametrize(
    ("duration_s", "code"),
    [(0.2, ErrorCode.AUDIO_TOO_SHORT), (30.51, ErrorCode.AUDIO_TOO_LONG)],
)
def test_clean_rejects_a_take_outside_the_intake_rules_without_denoising(
    duration_s: float, code: ErrorCode
) -> None:
    denoiser = FakeDenoiser()
    service = CleaningService(DenoiserRegistry([denoiser]))
    samples = np.zeros(int(duration_s * SAMPLE_RATE), dtype=np.float32)

    with pytest.raises(CleaningError) as failure:
        service.clean(AudioClip(samples, SAMPLE_RATE))

    assert failure.value.code == code
    assert denoiser.calls == 0


def test_clean_fails_when_no_method_is_available() -> None:
    service = CleaningService(DenoiserRegistry([FakeDenoiser(available=False)]))

    with pytest.raises(CleaningError) as failure:
        service.clean(noisy_take())

    assert failure.value.code == ErrorCode.SERVICE_UNAVAILABLE
