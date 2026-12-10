"""The cleaning use case: validate the clip, denoise it, measure the result."""

from dataclasses import dataclass

from audio_cleaning.domain.audio import AudioClip, validate_clip
from audio_cleaning.domain.denoiser import Denoiser
from audio_cleaning.domain.errors import CleaningError, ErrorCode
from audio_cleaning.domain.metrics import estimate_snr_db
from audio_cleaning.domain.registry import DenoiserRegistry


@dataclass(frozen=True, slots=True)
class CleaningResult:
    """A cleaned clip together with what produced it and how much it improved."""

    clip: AudioClip
    method: str
    method_version: str
    snr_before_db: float
    snr_after_db: float


class CleaningService:
    """Cleans clips with a method chosen by name or by default."""

    def __init__(
        self, registry: DenoiserRegistry, default_method: str | None = None
    ) -> None:
        self._registry = registry
        self._default_method = default_method

    @property
    def registry(self) -> DenoiserRegistry:
        return self._registry

    def clean(self, clip: AudioClip, method: str | None = None) -> CleaningResult:
        denoiser = self._select(method)
        validate_clip(clip)
        cleaned = denoiser.clean(clip)
        return CleaningResult(
            clip=cleaned,
            method=denoiser.name,
            method_version=denoiser.version,
            snr_before_db=estimate_snr_db(clip),
            snr_after_db=estimate_snr_db(cleaned),
        )

    def _select(self, method: str | None) -> Denoiser:
        if method is not None:
            return self._registry.get(method)
        denoiser = self._registry.default(self._default_method)
        if denoiser is None:
            raise CleaningError(
                ErrorCode.SERVICE_UNAVAILABLE, "No cleaning method is available"
            )
        return denoiser
