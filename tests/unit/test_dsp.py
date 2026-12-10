import numpy as np

from audio_cleaning.adapters.dsp import fit_length, resample
from audio_cleaning.domain.audio import AudioClip


def clip(num_frames: int, sample_rate: int) -> AudioClip:
    return AudioClip(np.linspace(0.0, 1.0, num_frames, dtype=np.float32), sample_rate)


def test_resample_returns_the_clip_itself_when_the_rate_matches() -> None:
    original = clip(480, 48_000)

    assert resample(original, 48_000) is original


def test_resample_changes_the_length_with_the_rate() -> None:
    assert resample(clip(44_100, 44_100), 48_000).num_frames == 48_000
    assert resample(clip(48_000, 48_000), 44_100).num_frames == 44_100


def test_resample_keeps_a_tone() -> None:
    time = np.arange(44_100) / 44_100
    tone = AudioClip(np.sin(2 * np.pi * 300 * time).astype(np.float32), 44_100)

    resampled = resample(tone, 48_000)

    expected = np.sin(2 * np.pi * 300 * np.arange(48_000) / 48_000)
    np.testing.assert_allclose(
        resampled.samples[480:-480], expected[480:-480], atol=0.01
    )


def test_fit_length_cuts_extra_frames() -> None:
    assert fit_length(np.ones(5, dtype=np.float32), 3).tolist() == [1.0, 1.0, 1.0]


def test_fit_length_pads_missing_frames_with_silence() -> None:
    assert fit_length(np.ones(2, dtype=np.float32), 4).tolist() == [1.0, 1.0, 0.0, 0.0]


def test_fit_length_keeps_samples_of_the_right_length() -> None:
    samples = np.ones(3, dtype=np.float32)

    assert fit_length(samples, 3) is samples
