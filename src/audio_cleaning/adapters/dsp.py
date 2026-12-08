"""Sample-level helpers the denoisers share: resampling and fixing the length."""

from math import gcd

import numpy as np
from numpy.typing import NDArray
from scipy.signal import resample_poly

from audio_cleaning.domain.audio import AudioClip


def resample(clip: AudioClip, sample_rate: int) -> AudioClip:
    """The same audio at `sample_rate`; the clip itself when the rate already matches.

    The result may be a few frames longer or shorter than `clip`.
    """
    if clip.sample_rate == sample_rate:
        return clip
    divisor = gcd(clip.sample_rate, sample_rate)
    resampled = resample_poly(
        clip.samples, sample_rate // divisor, clip.sample_rate // divisor
    )
    return AudioClip(np.ascontiguousarray(resampled, dtype=np.float32), sample_rate)


def fit_length(samples: NDArray[np.float32], num_frames: int) -> NDArray[np.float32]:
    """Cut or zero-pad `samples` so it has exactly `num_frames` frames."""
    if samples.shape[0] > num_frames:
        return samples[:num_frames]
    if samples.shape[0] == num_frames:
        return samples
    padded = np.zeros(num_frames, dtype=np.float32)
    padded[: samples.shape[0]] = samples
    return padded
