"""`deepfilternet3`: DeepFilterNet3 speech enhancement at 48 kHz.

The runtime that runs the model is optional: without it the method is unavailable.
"""

import importlib
import importlib.metadata
import logging
from collections.abc import Callable
from typing import Any, Final, Protocol

import numpy as np
from numpy.typing import NDArray

from audio_cleaning.adapters.dsp import fit_length, resample
from audio_cleaning.domain.audio import AudioClip
from audio_cleaning.domain.errors import CleaningError, ErrorCode

_logger = logging.getLogger(__name__)

RUNTIME_MODULE: Final[str] = "df.enhance"
"""The official `deepfilternet` package, used until the runtime that ships is chosen
(PyTorch package, Rust bindings or the `deep-filter` binary). Another runtime is
wrapped the same way: load it here and expose it as an `EnhancementRuntime`."""

RUNTIME_PACKAGE: Final[str] = "deepfilternet"
MODEL_SAMPLE_RATE: Final[int] = 48_000
UNAVAILABLE_VERSION: Final[str] = "unavailable"


class EnhancementRuntime(Protocol):
    """What the adapter needs from a DeepFilterNet runtime: it is versioned and
    turns mono 48 kHz samples into enhanced ones."""

    @property
    def version(self) -> str: ...

    def enhance(self, samples: NDArray[np.float32]) -> NDArray[np.float32]: ...


class _DeepFilterNetPackage:
    """The official PyTorch package: `init_df` loads DeepFilterNet3 at 48 kHz."""

    def __init__(
        self, enhance: Callable[..., Any], init_df: Callable[..., Any]
    ) -> None:
        model, state, _ = init_df()
        self._enhance = enhance
        self._model = model
        self._state = state

    @property
    def version(self) -> str:
        return importlib.metadata.version(RUNTIME_PACKAGE)

    def enhance(self, samples: NDArray[np.float32]) -> NDArray[np.float32]:
        # Only the runtime needs torch; the rest of the service does not.
        import torch

        audio = torch.from_numpy(np.ascontiguousarray(samples))[None, None, :]
        enhanced = self._enhance(self._model, self._state, audio)
        return np.ascontiguousarray(enhanced[0, 0].numpy(), dtype=np.float32)


def _load_runtime() -> EnhancementRuntime | None:
    """The DeepFilterNet runtime of this environment, or `None` when it cannot be used.

    A runtime that is not installed, or whose model does not load, only makes this
    method unavailable; the service keeps running with the other methods.
    """
    try:
        module = importlib.import_module(RUNTIME_MODULE)
        return _DeepFilterNetPackage(module.enhance, module.init_df)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        _logger.warning(
            "DeepFilterNet runtime is unusable (%s); the method is unavailable",
            type(exc).__name__,
        )
        return None


class DeepFilterNetDenoiser:
    """DeepFilterNet3, the trained speech-enhancement model, as a cleaning method.

    The model works at 48 kHz, so clips at 44.1 kHz are resampled on the way in
    and back on the way out; the result has the input's sample rate and length.
    """

    def __init__(self, runtime: EnhancementRuntime | None = None) -> None:
        self._runtime = runtime if runtime is not None else _load_runtime()

    @property
    def name(self) -> str:
        return "deepfilternet3"

    @property
    def version(self) -> str:
        if self._runtime is None:
            return UNAVAILABLE_VERSION
        return self._runtime.version

    def available(self) -> bool:
        return self._runtime is not None

    def clean(self, clip: AudioClip) -> AudioClip:
        if self._runtime is None:
            raise CleaningError(
                ErrorCode.SERVICE_UNAVAILABLE,
                "The DeepFilterNet runtime is not installed",
            )
        at_model_rate = resample(clip, MODEL_SAMPLE_RATE)
        enhanced = AudioClip(
            self._runtime.enhance(at_model_rate.samples), MODEL_SAMPLE_RATE
        )
        restored = resample(enhanced, clip.sample_rate)
        return AudioClip(
            fit_length(restored.samples, clip.num_frames), clip.sample_rate
        )
