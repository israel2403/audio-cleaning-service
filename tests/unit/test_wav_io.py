import numpy as np
import pytest
from numpy.typing import NDArray

from audio_cleaning.adapters.wav_io import MAX_WAV_BYTES, decode_wav, encode_wav
from audio_cleaning.domain.errors import CleaningError, ErrorCode
from tests.synth import wav_bytes

CAPTURE_RATES = [44_100, 48_000]


def pcm16_take(
    duration_s: float, sample_rate: int = 48_000
) -> tuple[bytes, NDArray[np.float32]]:
    time = np.arange(int(duration_s * sample_rate)) / sample_rate
    samples = (0.5 * np.sin(2 * np.pi * 300 * time)).astype(np.float32)
    return wav_bytes(samples, sample_rate), samples


@pytest.mark.parametrize("sample_rate", CAPTURE_RATES)
def test_decodes_pcm16_mono_at_both_capture_rates(sample_rate: int) -> None:
    data, samples = pcm16_take(1.0, sample_rate)

    clip = decode_wav(data)

    assert clip.sample_rate == sample_rate
    np.testing.assert_allclose(clip.samples, samples, atol=1 / 32768)


def test_round_trip_gives_back_the_same_samples() -> None:
    data, _ = pcm16_take(1.0)

    clip = decode_wav(data)

    np.testing.assert_array_equal(decode_wav(encode_wav(clip)).samples, clip.samples)


def test_accepts_wav_with_an_extensible_format_chunk() -> None:
    samples = (0.5 * np.sin(2 * np.pi * 300 * np.arange(48_000) / 48_000)).astype(
        np.float32
    )

    assert decode_wav(wav_bytes(samples, 48_000, format="WAVEX")).num_frames == 48_000


@pytest.mark.parametrize(
    ("format", "subtype"),
    [
        ("WAV", "FLOAT"),
        ("WAV", "PCM_24"),
        ("WAV", "PCM_32"),
        ("FLAC", "PCM_16"),
        ("OGG", "VORBIS"),
    ],
)
def test_rejects_every_format_but_pcm16_wav(format: str, subtype: str) -> None:
    time = np.arange(48_000) / 48_000
    samples = (0.5 * np.sin(2 * np.pi * 300 * time)).astype(np.float32)

    with pytest.raises(CleaningError) as failure:
        decode_wav(wav_bytes(samples, 48_000, subtype=subtype, format=format))

    assert failure.value.code == ErrorCode.AUDIO_FORMAT_UNSUPPORTED


def test_rejects_stereo() -> None:
    _, samples = pcm16_take(1.0)
    stereo = np.stack([samples, samples], axis=1)

    with pytest.raises(CleaningError) as failure:
        decode_wav(wav_bytes(stereo, 48_000))

    assert failure.value.code == ErrorCode.AUDIO_FORMAT_UNSUPPORTED


@pytest.mark.parametrize("sample_rate", [16_000, 22_050, 96_000])
def test_rejects_other_sample_rates(sample_rate: int) -> None:
    with pytest.raises(CleaningError) as failure:
        decode_wav(pcm16_take(1.0, sample_rate)[0])

    assert failure.value.code == ErrorCode.AUDIO_FORMAT_UNSUPPORTED


@pytest.mark.parametrize("data", [b"", b"not a wav file at all", b"RIFFxxxxWAVEjunk"])
def test_rejects_unreadable_files(data: bytes) -> None:
    with pytest.raises(CleaningError) as failure:
        decode_wav(data)

    assert failure.value.code == ErrorCode.AUDIO_CORRUPT


def test_rejects_a_file_cut_off_inside_its_data() -> None:
    data, _ = pcm16_take(1.0)

    with pytest.raises(CleaningError) as failure:
        decode_wav(data[: len(data) // 2])

    assert failure.value.code == ErrorCode.AUDIO_CORRUPT


def test_rejects_a_header_whose_data_is_missing() -> None:
    data, _ = pcm16_take(1.0)

    with pytest.raises(CleaningError) as failure:
        decode_wav(data[:44])

    assert failure.value.code == ErrorCode.AUDIO_CORRUPT


def test_rejects_a_file_without_a_data_chunk() -> None:
    fmt_chunk = b"fmt " + (16).to_bytes(4, "little") + (1).to_bytes(2, "little")
    fmt_chunk += (1).to_bytes(2, "little") + (48_000).to_bytes(4, "little")
    fmt_chunk += (
        (96_000).to_bytes(4, "little")
        + (2).to_bytes(2, "little")
        + (16).to_bytes(2, "little")
    )
    header = b"RIFF" + (4 + len(fmt_chunk)).to_bytes(4, "little") + b"WAVE"

    with pytest.raises(CleaningError) as failure:
        decode_wav(header + fmt_chunk)

    assert failure.value.code == ErrorCode.AUDIO_CORRUPT


def test_rejects_a_wav_without_samples() -> None:
    data, _ = pcm16_take(0.3)
    empty_data = data[:36] + b"data" + (0).to_bytes(4, "little")

    with pytest.raises(CleaningError) as failure:
        decode_wav(empty_data)

    assert failure.value.code == ErrorCode.AUDIO_TOO_SHORT


def test_rejects_audio_shorter_than_0_3_seconds() -> None:
    with pytest.raises(CleaningError) as failure:
        decode_wav(pcm16_take(0.2)[0])

    assert failure.value.code == ErrorCode.AUDIO_TOO_SHORT


def test_rejects_audio_longer_than_30_5_seconds() -> None:
    with pytest.raises(CleaningError) as failure:
        decode_wav(pcm16_take(30.51)[0])

    assert failure.value.code == ErrorCode.AUDIO_TOO_LONG


def test_rejects_audio_over_the_size_limit() -> None:
    with pytest.raises(CleaningError) as failure:
        decode_wav(b"\0" * (MAX_WAV_BYTES + 1))

    assert failure.value.code == ErrorCode.REQUEST_TOO_LARGE


def test_honours_a_smaller_size_limit() -> None:
    data, _ = pcm16_take(1.0)

    with pytest.raises(CleaningError) as failure:
        decode_wav(data, max_bytes=100)

    assert failure.value.code == ErrorCode.REQUEST_TOO_LARGE
