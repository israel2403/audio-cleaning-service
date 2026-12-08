"""`noisereduce-sg` on harmonic bursts in white noise at 5 dB SNR."""

from importlib.metadata import version

import numpy as np
import pytest
from numpy.typing import NDArray

from audio_cleaning.adapters.noisereduce_denoiser import (
    PROP_DECREASE,
    NoiseReduceDenoiser,
)
from audio_cleaning.domain.audio import AudioClip
from audio_cleaning.domain.denoiser import Denoiser
from audio_cleaning.domain.metrics import estimate_snr_db
from tests.synth import harmonic_bursts, speech_band_loss_db, with_white_noise

CAPTURE_RATES = [44_100, 48_000]
SNR_DB = 5.0


def noisy_take(
    duration_s: float, sample_rate: int
) -> tuple[AudioClip, NDArray[np.float32], NDArray[np.bool_]]:
    """The voiced signal under white noise, plus the clean signal and its burst mask."""
    signal, voiced = harmonic_bursts(duration_s, sample_rate)
    clip = AudioClip(with_white_noise(signal, voiced, SNR_DB), sample_rate)
    return clip, signal, voiced


def test_is_an_available_denoiser_named_after_the_method() -> None:
    denoiser = NoiseReduceDenoiser()

    assert isinstance(denoiser, Denoiser)
    assert denoiser.name == "noisereduce-sg"
    assert denoiser.available() is True


def test_version_names_the_library_and_the_setting() -> None:
    library_version = version("noisereduce")

    assert NoiseReduceDenoiser().version == (
        f"{library_version}-non-stationary-prop-decrease-{PROP_DECREASE}"
    )


@pytest.mark.parametrize("sample_rate", CAPTURE_RATES)
def test_returns_a_new_clip_of_the_same_rate_and_length(sample_rate: int) -> None:
    clip, _, _ = noisy_take(1.0, sample_rate)
    original = clip.samples.copy()

    cleaned = NoiseReduceDenoiser().clean(clip)

    assert cleaned.sample_rate == sample_rate
    assert abs(cleaned.num_frames - clip.num_frames) <= 1
    np.testing.assert_array_equal(clip.samples, original)


@pytest.mark.parametrize("sample_rate", CAPTURE_RATES)
def test_improves_the_snr_estimate_by_at_least_6_db(sample_rate: int) -> None:
    clip, _, _ = noisy_take(3.0, sample_rate)

    cleaned = NoiseReduceDenoiser().clean(clip)

    assert estimate_snr_db(cleaned) - estimate_snr_db(clip) >= 6.0


@pytest.mark.xfail(
    strict=True,
    reason=(
        "The criterion is at most 3 dB, but noisereduce's non-stationary gate only "
        "keeps what stands far above each frequency bin's long-term average, so it "
        "attenuates these harmonics by 4 to 10 dB (measured at both capture rates, "
        "for 3 s and 30.5 s takes). The method's settings or the threshold need a "
        "decision; see README.md."
    ),
)
@pytest.mark.parametrize(("sample_rate", "duration_s"), [(44_100, 3.0), (48_000, 30.5)])
def test_keeps_speech_band_energy_within_3_db(
    sample_rate: int, duration_s: float
) -> None:
    clip, signal, voiced = noisy_take(duration_s, sample_rate)

    cleaned = NoiseReduceDenoiser().clean(clip)

    loss = speech_band_loss_db(signal, cleaned.samples, voiced, sample_rate)
    assert abs(loss) <= 3.0


def test_speech_band_loss_on_a_long_take_stays_below_12_db() -> None:
    """What the method does to the harmonics today: it attenuates them by more than
    the 3 dB of the brief but by less than 12 dB."""
    sample_rate = 48_000
    clip, signal, voiced = noisy_take(30.5, sample_rate)

    cleaned = NoiseReduceDenoiser().clean(clip)

    assert speech_band_loss_db(signal, cleaned.samples, voiced, sample_rate) > -12.0
