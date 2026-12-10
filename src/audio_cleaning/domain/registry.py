"""The denoisers the service knows, kept by name in preference order."""

from collections.abc import Iterable

from audio_cleaning.domain.denoiser import Denoiser
from audio_cleaning.domain.errors import CleaningError, ErrorCode


class DenoiserRegistry:
    """Denoisers by name.

    The registration order is the preference order: when the caller does not ask
    for a method, the first available one is used. To add a method, register one
    more denoiser; nothing else changes.
    """

    def __init__(self, denoisers: Iterable[Denoiser] = ()) -> None:
        self._denoisers: dict[str, Denoiser] = {}
        for denoiser in denoisers:
            self.register(denoiser)

    @property
    def denoisers(self) -> tuple[Denoiser, ...]:
        """All registered denoisers, in preference order."""
        return tuple(self._denoisers.values())

    def register(self, denoiser: Denoiser) -> None:
        if denoiser.name in self._denoisers:
            raise ValueError(
                f"A denoiser named {denoiser.name!r} is already registered"
            )
        self._denoisers[denoiser.name] = denoiser

    def get(self, name: str) -> Denoiser:
        """The denoiser called `name`, which has to be registered and available."""
        denoiser = self._denoisers.get(name)
        if denoiser is None:
            raise CleaningError(
                ErrorCode.INVALID_VALUE,
                f"Unknown cleaning method {name!r}",
                parameter="method",
            )
        if not denoiser.available():
            raise CleaningError(
                ErrorCode.INVALID_VALUE,
                f"Cleaning method {name!r} is not available",
                parameter="method",
            )
        return denoiser

    def default(self, preferred: str | None = None) -> Denoiser | None:
        """The denoiser to use when the caller names none.

        `preferred` is used when it is registered and available; otherwise the first
        available denoiser is. `None` means no method can run in this process.
        """
        if preferred is not None:
            denoiser = self._denoisers.get(preferred)
            if denoiser is not None and denoiser.available():
                return denoiser
        return next((d for d in self._denoisers.values() if d.available()), None)

    def any_available(self) -> bool:
        """Whether at least one registered method can run in this process."""
        return self.default() is not None
