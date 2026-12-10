"""The clip every method works on, and the intake rules a clip must satisfy."""

from dataclasses import dataclass
from typing import Final

import numpy as np
from numpy.typing import NDArray

from audio_cleaning.domain.errors import CleaningError, ErrorCode

ALLOWED_SAMPLE_RATES: Final[frozenset[int]] = frozenset({44_100, 48_000})
"""The two capture formats of the corpus; no resampling happens for `noisereduce-sg`."""

MIN_DURATION_S: Final[float] = 0.3
MAX_DURATION_S: Final[float] = 30.5


@dataclass(frozen=True, slots=True, eq=False)
class AudioClip:
    """Mono PCM audio: float32 samples in [-1, 1), `sample_rate` frames per second."""

    samples: NDArray[np.float32]
    sample_rate: int

    def __post_init__(self) -> None:
        if self.samples.ndim != 1:
            raise ValueError(
                "AudioClip must be mono: samples has to be one-dimensional"
            )
        if self.samples.dtype != np.float32:
            raise ValueError("AudioClip samples must be float32")
        if self.sample_rate <= 0:
            raise ValueError("AudioClip sample_rate must be positive")

    @property
    def num_frames(self) -> int:
        return int(self.samples.shape[0])

    @property
    def duration_s(self) -> float:
        return self.num_frames / self.sample_rate


def validate_clip(clip: AudioClip) -> None:
    """Reject a clip the service cannot clean.

    The rules are those of recording-service's intake, so both services agree on
    what a valid take is: 44.1 or 48 kHz and 0.3 to 30.5 seconds long.
    """
    if clip.sample_rate not in ALLOWED_SAMPLE_RATES:
        raise CleaningError(
            ErrorCode.AUDIO_FORMAT_UNSUPPORTED,
            f"Unsupported sample rate: {clip.sample_rate} Hz",
        )
    if clip.duration_s < MIN_DURATION_S:
        raise CleaningError(
            ErrorCode.AUDIO_TOO_SHORT,
            f"Audio is {clip.duration_s:.3f} s long, the minimum is {MIN_DURATION_S} s",
        )
    if clip.duration_s > MAX_DURATION_S:
        raise CleaningError(
            ErrorCode.AUDIO_TOO_LONG,
            f"Audio is {clip.duration_s:.3f} s long, the maximum is {MAX_DURATION_S} s",
        )
