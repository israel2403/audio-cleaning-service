"""Composition root: the methods this deployment offers, most preferred first."""

from audio_cleaning.adapters.deepfilternet_denoiser import DeepFilterNetDenoiser
from audio_cleaning.adapters.noisereduce_denoiser import NoiseReduceDenoiser
from audio_cleaning.domain.registry import DenoiserRegistry


def build_registry() -> DenoiserRegistry:
    """Register every denoiser.

    The order is the preference order: `deepfilternet3` is the default method of
    the plan and `noisereduce-sg` takes over whenever the model cannot run. A new
    method is one more class, added here in the position it should have.
    """
    return DenoiserRegistry([DeepFilterNetDenoiser(), NoiseReduceDenoiser()])
