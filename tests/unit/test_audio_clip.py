import numpy as np
import pytest

from audio_cleaning.domain.audio import AudioClip, validate_clip
from audio_cleaning.domain.errors import CleaningError, ErrorCode

SAMPLE_RATE = 48_000


def tone(duration_s: float, sample_rate: int = SAMPLE_RATE) -> AudioClip:
    time = np.arange(int(duration_s * sample_rate)) / sample_rate
    samples = (0.3 * np.sin(2 * np.pi * 300 * time)).astype(np.float32)
    return AudioClip(samples, sample_rate)


def test_clip_must_be_mono_float32_at_a_positive_rate() -> None:
    with pytest.raises(ValueError, match="mono"):
        AudioClip(np.zeros((10, 1), dtype=np.float32), SAMPLE_RATE)
    with pytest.raises(ValueError, match="float32"):
        AudioClip(np.zeros(10, dtype=np.float64), SAMPLE_RATE)
    with pytest.raises(ValueError, match="positive"):
        AudioClip(np.zeros(10, dtype=np.float32), 0)


def test_clip_measures_its_length() -> None:
    clip = tone(0.3)

    assert clip.num_frames == 14_400
    assert clip.duration_s == pytest.approx(0.3)


@pytest.mark.parametrize("duration_s", [0.3, 30.5])
def test_validate_clip_accepts_a_take_at_the_intake_limits(duration_s: float) -> None:
    validate_clip(tone(duration_s))


@pytest.mark.parametrize(
    ("duration_s", "code"),
    [(0.29, ErrorCode.AUDIO_TOO_SHORT), (30.51, ErrorCode.AUDIO_TOO_LONG)],
)
def test_validate_clip_rejects_a_take_outside_the_duration_limits(
    duration_s: float, code: ErrorCode
) -> None:
    with pytest.raises(CleaningError) as failure:
        validate_clip(tone(duration_s))

    assert failure.value.code == code


@pytest.mark.parametrize("sample_rate", [16_000, 22_050, 96_000])
def test_validate_clip_rejects_other_sample_rates(sample_rate: int) -> None:
    with pytest.raises(CleaningError) as failure:
        validate_clip(tone(1.0, sample_rate))

    assert failure.value.code == ErrorCode.AUDIO_FORMAT_UNSUPPORTED
