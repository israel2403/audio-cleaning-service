"""Decode and encode the WAV files recording-service sends.

Only PCM16 mono at 44.1 or 48 kHz is accepted, like on the recording-service side.
"""

import io
from typing import Final

import numpy as np
import soundfile as sf

from audio_cleaning.domain.audio import ALLOWED_SAMPLE_RATES, AudioClip, validate_clip
from audio_cleaning.domain.errors import CleaningError, ErrorCode

MAX_WAV_BYTES: Final[int] = 8 * 1024 * 1024
"""The upload limit of recording-service. A 30.5 s take at 48 kHz PCM16 is 2.9 MiB."""

_WAV_CONTAINERS: Final[frozenset[str]] = frozenset({"WAV", "WAVEX"})
_PCM16: Final[str] = "PCM_16"
_DATA_CHUNK: Final[bytes] = b"data"
_RIFF_HEADER_BYTES: Final[int] = 12
_CHUNK_HEADER_BYTES: Final[int] = 8


def decode_wav(data: bytes, max_bytes: int = MAX_WAV_BYTES) -> AudioClip:
    """Decode a WAV file into a clip.

    Raises `CleaningError` with `REQUEST_TOO_LARGE` above `max_bytes`; with
    `AUDIO_FORMAT_UNSUPPORTED` for anything but PCM16 mono WAV at 44.1 or 48 kHz;
    with `AUDIO_CORRUPT` for files libsndfile cannot read or that are shorter than
    their data chunk announces; and with the codes of `validate_clip` for a clip
    outside the intake rules (shorter than 0.3 s, longer than 30.5 s).
    """
    if len(data) > max_bytes:
        raise CleaningError(
            ErrorCode.REQUEST_TOO_LARGE,
            f"Audio is {len(data)} bytes, the limit is {max_bytes}",
        )
    try:
        with sf.SoundFile(io.BytesIO(data)) as snd:
            _check_format(snd.format, snd.subtype, snd.channels, snd.samplerate)
            _check_data_chunk(data)
            samples = snd.read(dtype="float32", always_2d=False)
            sample_rate = snd.samplerate
    except sf.SoundFileError as exc:
        raise CleaningError(
            ErrorCode.AUDIO_CORRUPT, "Audio cannot be read as a WAV file"
        ) from exc
    clip = AudioClip(np.ascontiguousarray(samples, dtype=np.float32), sample_rate)
    validate_clip(clip)
    return clip


def encode_wav(clip: AudioClip) -> bytes:
    """Encode a clip as PCM16 WAV, the format recording-service stores and plays."""
    buffer = io.BytesIO()
    sf.write(buffer, clip.samples, clip.sample_rate, format="WAV", subtype=_PCM16)
    return buffer.getvalue()


def _check_format(
    container: str, subtype: str, channels: int, sample_rate: int
) -> None:
    problem = None
    if container not in _WAV_CONTAINERS:
        problem = f"{container} container instead of WAV"
    elif subtype != _PCM16:
        problem = f"{subtype} samples instead of PCM 16-bit"
    elif channels != 1:
        problem = f"{channels} channels instead of one"
    elif sample_rate not in ALLOWED_SAMPLE_RATES:
        problem = f"{sample_rate} Hz instead of 44100 or 48000 Hz"
    if problem is not None:
        raise CleaningError(
            ErrorCode.AUDIO_FORMAT_UNSUPPORTED,
            f"Audio must be PCM16 mono WAV at 44100 or 48000 Hz; it has {problem}",
        )


def _check_data_chunk(data: bytes) -> None:
    """Reject a file shorter than its `data` chunk header announces.

    libsndfile would quietly decode the frames that are there; the clip would then
    be cleaned and returned as if it were complete.
    """
    offset = _RIFF_HEADER_BYTES
    declared: int | None = None
    while offset + _CHUNK_HEADER_BYTES <= len(data):
        chunk_id = data[offset : offset + 4]
        chunk_size = int.from_bytes(
            data[offset + 4 : offset + _CHUNK_HEADER_BYTES], "little"
        )
        if chunk_id == _DATA_CHUNK:
            declared = chunk_size
            offset += _CHUNK_HEADER_BYTES
            break
        offset += _CHUNK_HEADER_BYTES + chunk_size + (chunk_size & 1)
    if declared is None:
        raise CleaningError(ErrorCode.AUDIO_CORRUPT, "WAV file has no data chunk")
    if len(data) - offset < declared:
        raise CleaningError(
            ErrorCode.AUDIO_CORRUPT, "WAV file is shorter than its header announces"
        )
