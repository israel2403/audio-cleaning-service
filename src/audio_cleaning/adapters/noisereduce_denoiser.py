"""`noisereduce-sg`: spectral gating with the `noisereduce` package."""

from importlib.metadata import version
from typing import Final

import noisereduce as nr
import numpy as np

from audio_cleaning.adapters.dsp import fit_length
from audio_cleaning.domain.audio import AudioClip

N_STD_THRESHOLD: Final[float] = 1.0
"""How many standard deviations above a bin's mean level it has to rise
to count as signal."""

PROP_DECREASE: Final[float] = 0.9
"""How much of the noise the gate removes; 0.9 is gentler on speech than all of it."""


class NoiseReduceDenoiser:
    """Spectral gating in stationary mode.

    The fallback for when the model cannot run: the noise level of each frequency
    bin is the mean level of that bin over the recording, so no noise profile is
    needed. Everything but the two settings above is left at the library defaults.
    """

    @property
    def name(self) -> str:
        return "noisereduce-sg"

    @property
    def version(self) -> str:
        """The library version plus the settings that shape the output, so that
        cleaned files stay reproducible when any of them changes."""
        return (
            f"{version('noisereduce')}-stationary-nstd-{N_STD_THRESHOLD}"
            f"-prop-{PROP_DECREASE}"
        )

    def available(self) -> bool:
        return True

    def clean(self, clip: AudioClip) -> AudioClip:
        reduced = nr.reduce_noise(
            y=clip.samples,
            sr=clip.sample_rate,
            stationary=True,
            n_std_thresh_stationary=N_STD_THRESHOLD,
            prop_decrease=PROP_DECREASE,
        )
        samples = fit_length(np.asarray(reduced, dtype=np.float32), clip.num_frames)
        return AudioClip(samples, clip.sample_rate)
