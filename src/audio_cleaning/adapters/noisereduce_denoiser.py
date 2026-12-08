"""`noisereduce-sg`: spectral gating with the `noisereduce` package."""

from importlib.metadata import version
from typing import Final

import noisereduce as nr
import numpy as np

from audio_cleaning.adapters.dsp import fit_length
from audio_cleaning.domain.audio import AudioClip

PROP_DECREASE: Final[float] = 0.9
"""How much of the noise the gate removes; 0.9 is gentler on speech than all of it."""


class NoiseReduceDenoiser:
    """Spectral gating in non-stationary mode.

    A light method for comparison: the noise threshold follows the recording itself,
    so no noise profile is needed. Everything but `prop_decrease` is left at the
    library defaults.
    """

    @property
    def name(self) -> str:
        return "noisereduce-sg"

    @property
    def version(self) -> str:
        """The library version plus the setting that shapes the output, so that
        cleaned files stay reproducible when either of them changes."""
        return f"{version('noisereduce')}-non-stationary-prop-decrease-{PROP_DECREASE}"

    def available(self) -> bool:
        return True

    def clean(self, clip: AudioClip) -> AudioClip:
        reduced = nr.reduce_noise(
            y=clip.samples,
            sr=clip.sample_rate,
            stationary=False,
            prop_decrease=PROP_DECREASE,
        )
        samples = fit_length(np.asarray(reduced, dtype=np.float32), clip.num_frames)
        return AudioClip(samples, clip.sample_rate)
