"""The port every noise-reduction method implements (Strategy pattern)."""

from typing import Protocol, runtime_checkable

from audio_cleaning.domain.audio import AudioClip


@runtime_checkable
class Denoiser(Protocol):
    """A noise-reduction method.

    `clean` returns a new clip with the same sample rate and (within a frame) the
    same length as the input; it never modifies the clip it is given. `available`
    says whether the method can run in this process, for example because its
    model or runtime is installed.
    """

    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    def available(self) -> bool: ...

    def clean(self, clip: AudioClip) -> AudioClip: ...
