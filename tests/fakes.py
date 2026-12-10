"""Test doubles that honor the `Denoiser` contract."""

from audio_cleaning.domain.audio import AudioClip


class FakeDenoiser:
    """A denoiser that scales the samples; for tests that need no DSP."""

    def __init__(
        self,
        name: str = "fake",
        version: str = "1.0.0",
        available: bool = True,
        gain: float = 0.5,
        error: Exception | None = None,
    ) -> None:
        self._name = name
        self._version = version
        self._available = available
        self._gain = gain
        self._error = error
        self.calls = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    def available(self) -> bool:
        return self._available

    def clean(self, clip: AudioClip) -> AudioClip:
        self.calls += 1
        if self._error is not None:
            raise self._error
        return AudioClip(clip.samples * self._gain, clip.sample_rate)
