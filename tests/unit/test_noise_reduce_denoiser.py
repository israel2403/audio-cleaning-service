"""`noisereduce-sg` on harmonic bursts in white noise.

The thresholds are those of the decision on the method's settings: at 5 dB SNR it
has to raise the SNR estimate by 6 dB while losing at most 6 dB of the speech-band
energy; at 15 dB SNR the loss has to stay within 4 dB.
"""

from importlib.metadata import version

import numpy as np
import pytest
from numpy.typing import NDArray

from audio_cleaning.adapters.noisereduce_denoiser import (
    N_STD_THRESHOLD,
    PROP_DECREASE,
    NoiseReduceDenoiser,
)
from audio_cleaning.domain.audio import AudioClip
from audio_cleaning.domain.denoiser import Denoiser
from audio_cleaning.domain.metrics import estimate_snr_db
from tests.synth import harmonic_bursts, speech_band_loss_db, with_white_noise

CAPTURE_RATES = [44_100, 48_000]
TAKE_DURATIONS_S = [3.0, 30.5]
LOW_SNR_DB = 5.0
HIGH_SNR_DB = 15.0


def noisy_take(duration_s: float, sample_rate: int) -> AudioClip:
    """The voiced signal under white noise at 5 dB SNR."""
    signal, voiced = harmonic_bursts(duration_s, sample_rate)
    return AudioClip(with_white_noise(signal, voiced, LOW_SNR_DB), sample_rate)


def measure(duration_s: float, sample_rate: int, snr_db: float) -> tuple[float, float]:
    """Clean the voiced signal under noise at `snr_db` and return by how many dB the
    SNR estimate rose and by how many dB the speech-band energy fell."""
    signal, voiced = harmonic_bursts(duration_s, sample_rate)
    clip = AudioClip(with_white_noise(signal, voiced, snr_db), sample_rate)

    cleaned = NoiseReduceDenoiser().clean(clip)

    gain = estimate_snr_db(cleaned) - estimate_snr_db(clip)
    loss = speech_band_loss_db(signal, cleaned.samples, voiced, sample_rate)
    return gain, loss


def test_is_an_available_denoiser_named_after_the_method() -> None:
    denoiser = NoiseReduceDenoiser()

    assert isinstance(denoiser, Denoiser)
    assert denoiser.name == "noisereduce-sg"
    assert denoiser.available() is True


def test_version_names_the_library_and_the_settings() -> None:
    library_version = version("noisereduce")

    assert NoiseReduceDenoiser().version == (
        f"{library_version}-stationary-nstd-{N_STD_THRESHOLD}-prop-{PROP_DECREASE}"
    )


@pytest.mark.parametrize("sample_rate", CAPTURE_RATES)
def test_returns_a_new_clip_of_the_same_rate_and_length(sample_rate: int) -> None:
    clip = noisy_take(1.0, sample_rate)
    original = clip.samples.copy()

    cleaned = NoiseReduceDenoiser().clean(clip)

    assert cleaned.sample_rate == sample_rate
    assert abs(cleaned.num_frames - clip.num_frames) <= 1
    np.testing.assert_array_equal(clip.samples, original)


@pytest.mark.parametrize("sample_rate", CAPTURE_RATES)
@pytest.mark.parametrize("duration_s", TAKE_DURATIONS_S)
def test_at_5_db_snr_it_gains_6_db_and_loses_at_most_6_db_of_the_speech_band(
    sample_rate: int, duration_s: float
) -> None:
    gain, loss = measure(duration_s, sample_rate, LOW_SNR_DB)

    assert gain >= 6.0
    assert abs(loss) <= 6.0


def test_at_15_db_snr_it_gains_6_db_and_loses_at_most_4_db_of_the_speech_band() -> None:
    gain, loss = measure(10.0, 48_000, HIGH_SNR_DB)

    assert gain >= 6.0
    assert abs(loss) <= 4.0


def test_the_cleaned_samples_are_finite() -> None:
    cleaned = NoiseReduceDenoiser().clean(noisy_take(1.0, 48_000))

    finite: NDArray[np.bool_] = np.isfinite(cleaned.samples)
    assert finite.all()
