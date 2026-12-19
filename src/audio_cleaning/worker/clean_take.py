"""The worker's use case: clean one stored take into the `cleaned` bucket."""

import hashlib
from dataclasses import dataclass
from typing import Protocol

from audio_cleaning.adapters.wav_io import MAX_WAV_BYTES, decode_wav, encode_wav
from audio_cleaning.domain.errors import CleaningError, ErrorCode
from audio_cleaning.domain.service import CleaningService
from audio_cleaning.worker.events import CleanedTake, TakeStored


class TransientError(Exception):
    """Storage or broker trouble that may pass: retry the same take later."""


class PermanentError(Exception):
    """The take can never be cleaned as it is: send it to the dead-letter topic."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True, slots=True)
class StoredObject:
    """An object's user metadata (lower-case keys), as the store returns it."""

    metadata: dict[str, str]


class ObjectStore(Protocol):
    """S3-like storage. Missing objects are `None`; any other failure raises
    `TransientError`."""

    def get(self, bucket: str, key: str) -> bytes | None: ...

    def head(self, bucket: str, key: str) -> StoredObject | None: ...

    def put(
        self, bucket: str, key: str, data: bytes, metadata: dict[str, str]
    ) -> None: ...


# Metadata written with every cleaned object: enough to answer a replay without
# cleaning again.
_SOURCE = "source-sha256"
_METHOD = "method"
_VERSION = "method-version"
_SHA = "sha256"
_DURATION = "duration-ms"
_SNR_BEFORE = "snr-before-db"
_SNR_AFTER = "snr-after-db"


class CleanTake:
    """Read the original, clean it with the default method and store the copy.

    Idempotent: a copy that already exists for the same original and method version
    is reused, so replaying a take does not clean it again. The original is checked
    against its SHA-256 before use, and is never modified.
    """

    def __init__(
        self,
        service: CleaningService,
        store: ObjectStore,
        originals_bucket: str,
        cleaned_bucket: str,
        method: str | None = None,
    ) -> None:
        self._service = service
        self._store = store
        self._originals = originals_bucket
        self._cleaned = cleaned_bucket
        self._method = method

    def __call__(self, take: TakeStored) -> CleanedTake:
        denoiser = self._service.registry.default(self._method)
        if denoiser is None:
            # A deployment without any method cannot clean anything: wait, do not
            # dead-letter every take.
            raise TransientError("No cleaning method is available")
        key = take.cleaned_key(denoiser.name)
        existing = self._store.head(self._cleaned, key)
        if existing is not None:
            reused = self._reuse(take, key, existing, denoiser.version)
            if reused is not None:
                return reused

        original = self._store.get(self._originals, take.original_key)
        if original is None:
            raise PermanentError(
                ErrorCode.RESOURCE_NOT_FOUND, "Original take is missing"
            )
        if len(original) > MAX_WAV_BYTES:
            raise PermanentError(
                ErrorCode.REQUEST_TOO_LARGE, "Original take is too large"
            )
        if hashlib.sha256(original).hexdigest() != take.sha256:
            raise PermanentError(
                ErrorCode.AUDIO_CORRUPT, "Original take does not match its hash"
            )
        try:
            clip = decode_wav(original)
            result = self._service.clean(clip, denoiser.name)
        except CleaningError as exc:
            raise PermanentError(exc.code, str(exc)) from exc
        cleaned = encode_wav(result.clip)
        copy = CleanedTake(
            take=take,
            bucket=self._cleaned,
            key=key,
            sha256=hashlib.sha256(cleaned).hexdigest(),
            method=result.method,
            method_version=result.method_version,
            duration_ms=round(result.clip.duration_s * 1000),
            snr_before_db=round(result.snr_before_db, 2),
            snr_after_db=round(result.snr_after_db, 2),
        )
        self._store.put(self._cleaned, key, cleaned, _metadata(copy))
        return copy

    def _reuse(
        self, take: TakeStored, key: str, existing: StoredObject, version: str
    ) -> CleanedTake | None:
        meta = existing.metadata
        if meta.get(_SOURCE) != take.sha256 or meta.get(_VERSION) != version:
            return None
        try:
            return CleanedTake(
                take=take,
                bucket=self._cleaned,
                key=key,
                sha256=meta[_SHA],
                method=meta[_METHOD],
                method_version=meta[_VERSION],
                duration_ms=int(meta[_DURATION]),
                snr_before_db=float(meta[_SNR_BEFORE]),
                snr_after_db=float(meta[_SNR_AFTER]),
            )
        except (KeyError, ValueError):
            # Incomplete metadata: clean again and overwrite.
            return None


def _metadata(copy: CleanedTake) -> dict[str, str]:
    return {
        _SOURCE: copy.take.sha256,
        _METHOD: copy.method,
        _VERSION: copy.method_version,
        _SHA: copy.sha256,
        _DURATION: str(copy.duration_ms),
        _SNR_BEFORE: f"{copy.snr_before_db:.2f}",
        _SNR_AFTER: f"{copy.snr_after_db:.2f}",
    }
