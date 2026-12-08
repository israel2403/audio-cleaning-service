"""Quality metrics: an SNR estimate that needs no clean reference recording."""

from typing import Final

import numpy as np
from numpy.typing import NDArray

from audio_cleaning.domain.audio import AudioClip

FRAME_SECONDS: Final[float] = 0.02
SPEECH_PERCENTILE: Final[float] = 70.0
NOISE_PERCENTILE: Final[float] = 20.0
MAX_SNR_DB: Final[float] = 60.0
"""The estimate is capped here, far above what a real recording reaches."""

ZERO_SNR_DB: Final[float] = 0.0
"""What silence or a signal without loud/quiet contrast reports."""


def frame_powers(clip: AudioClip) -> NDArray[np.float64]:
    """Mean square of each 20 ms frame; a remainder shorter than a frame is dropped."""
    frame_length = max(1, round(clip.sample_rate * FRAME_SECONDS))
    frame_count = clip.num_frames // frame_length
    if frame_count == 0:
        return np.empty(0, dtype=np.float64)
    usable = clip.samples[: frame_count * frame_length]
    frames = usable.reshape(frame_count, frame_length).astype(np.float64)
    return np.mean(frames * frames, axis=1)


def estimate_snr_db(clip: AudioClip) -> float:
    """Estimate the signal-to-noise ratio in dB with an energy-based VAD.

    The loudest 30 % of the 20 ms frames (those above the 70th percentile of frame
    energy) count as speech and the quietest 20 % (below the 20th percentile) as
    noise; the estimate is the ratio of their mean powers. It therefore assumes the
    clip has pauses: a signal that is equally loud all the time has no contrast and
    reports `ZERO_SNR_DB`, as does silence.
    """
    powers = np.sort(frame_powers(clip))
    if powers.size == 0 or powers[-1] == 0.0:
        return ZERO_SNR_DB
    speech_count = _count(powers.size, 100.0 - SPEECH_PERCENTILE)
    noise_count = _count(powers.size, NOISE_PERCENTILE)
    speech_power = float(powers[-speech_count:].mean())
    noise_power = float(powers[:noise_count].mean())
    if noise_power == 0.0:
        return MAX_SNR_DB
    return min(float(10.0 * np.log10(speech_power / noise_power)), MAX_SNR_DB)


def _count(frame_count: int, share_percent: float) -> int:
    return max(1, round(frame_count * share_percent / 100.0))
