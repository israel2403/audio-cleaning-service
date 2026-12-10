import numpy as np
import pytest
from numpy.testing import assert_allclose

from audio_cleaning.domain.audio import AudioClip
from audio_cleaning.domain.metrics import MAX_SNR_DB, estimate_snr_db, frame_powers
from tests.synth import harmonic_bursts, with_white_noise

SAMPLE_RATE = 48_000


def bursts_in_noise(snr_db: float) -> AudioClip:
    signal, voiced = harmonic_bursts(3.0, SAMPLE_RATE)
    return AudioClip(with_white_noise(signal, voiced, snr_db), SAMPLE_RATE)


@pytest.mark.parametrize("snr_db", [0, 10, 20])
def test_estimate_matches_the_ratio_of_loud_to_quiet_frames(snr_db: float) -> None:
    """The loud frames carry the noise as well as the speech, so the estimate of
    a signal at `snr_db` is 10·log10(1 + SNR)."""
    expected = 10 * np.log10(1 + 10 ** (snr_db / 10))

    assert estimate_snr_db(bursts_in_noise(snr_db)) == pytest.approx(expected, abs=0.5)


def test_silence_has_no_contrast_and_reports_zero() -> None:
    silence = AudioClip(np.zeros(SAMPLE_RATE, dtype=np.float32), SAMPLE_RATE)

    assert estimate_snr_db(silence) == 0.0


def test_a_signal_without_pauses_reports_about_zero() -> None:
    time = np.arange(2 * SAMPLE_RATE) / SAMPLE_RATE
    tone = (0.3 * np.sin(2 * np.pi * 300 * time)).astype(np.float32)

    assert estimate_snr_db(AudioClip(tone, SAMPLE_RATE)) == pytest.approx(0.0, abs=0.5)


def test_bursts_without_noise_reach_the_cap() -> None:
    signal, _ = harmonic_bursts(1.0, SAMPLE_RATE)

    assert estimate_snr_db(AudioClip(signal, SAMPLE_RATE)) == MAX_SNR_DB


def test_clip_shorter_than_a_frame_reports_zero() -> None:
    assert (
        estimate_snr_db(AudioClip(np.ones(100, dtype=np.float32), SAMPLE_RATE)) == 0.0
    )


def test_frame_powers_drop_what_is_shorter_than_a_frame() -> None:
    clip = AudioClip(np.full(1000, 0.5, dtype=np.float32), SAMPLE_RATE)

    assert_allclose(frame_powers(clip), [0.25])
