import hashlib

import pytest

from audio_cleaning.adapters.noisereduce_denoiser import NoiseReduceDenoiser
from audio_cleaning.adapters.wav_io import MAX_WAV_BYTES, decode_wav
from audio_cleaning.domain.registry import DenoiserRegistry
from audio_cleaning.domain.service import CleaningService
from audio_cleaning.worker.clean_take import CleanTake, PermanentError, TransientError
from tests.fakes import FakeDenoiser
from tests.synth import tone_wav
from tests.worker.support import MemoryStore, take_stored, take_wav


def cleaner(store: MemoryStore, *denoisers: object) -> CleanTake:
    registry = DenoiserRegistry(denoisers or [NoiseReduceDenoiser()])  # type: ignore[arg-type]
    return CleanTake(CleaningService(registry), store, "recordings", "cleaned")


def stored(store: MemoryStore, audio: bytes) -> None:
    take = take_stored(audio)
    store.add("recordings", take.original_key, audio)


def test_cleans_the_original_into_the_cleaned_bucket() -> None:
    store = MemoryStore()
    audio = take_wav()
    stored(store, audio)
    take = take_stored(audio)

    copy = cleaner(store)(take)

    data, metadata = store.objects[("cleaned", copy.key)]
    assert copy.key == take.cleaned_key("noisereduce-sg")
    assert copy.uri == f"s3://cleaned/{copy.key}"
    assert copy.sha256 == hashlib.sha256(data).hexdigest()
    assert copy.duration_ms == 1000
    assert decode_wav(data).sample_rate == 48_000
    assert metadata["source-sha256"] == take.sha256
    assert metadata["method"] == "noisereduce-sg"
    # The original is left as it was.
    assert store.get("recordings", take.original_key) == audio


def test_a_replay_reuses_the_existing_copy() -> None:
    store = MemoryStore()
    audio = take_wav()
    stored(store, audio)
    take = take_stored(audio)
    clean = cleaner(store)

    first = clean(take)
    again = clean(take)

    assert store.puts == 1
    assert again == first


def test_a_copy_from_another_method_version_is_cleaned_again() -> None:
    store = MemoryStore()
    audio = take_wav()
    stored(store, audio)
    take = take_stored(audio)
    cleaner(store, FakeDenoiser("m", version="1"))(take)

    cleaner(store, FakeDenoiser("m", version="2"))(take)

    assert store.puts == 2


def test_incomplete_metadata_on_a_copy_is_cleaned_again() -> None:
    store = MemoryStore()
    audio = take_wav()
    stored(store, audio)
    take = take_stored(audio)
    store.objects[("cleaned", take.cleaned_key("m"))] = (
        b"x",
        {"source-sha256": take.sha256, "method-version": "1"},
    )

    copy = cleaner(store, FakeDenoiser("m", version="1"))(take)

    assert store.puts == 1
    assert copy.method == "m"


def test_a_missing_original_is_permanent() -> None:
    with pytest.raises(PermanentError) as error:
        cleaner(MemoryStore())(take_stored(take_wav()))
    assert error.value.code == "RESOURCE_NOT_FOUND"


def test_an_original_that_does_not_match_its_hash_is_corrupt() -> None:
    store = MemoryStore()
    audio = take_wav()
    take = take_stored(audio)
    store.add("recordings", take.original_key, audio[:-10])

    with pytest.raises(PermanentError) as error:
        cleaner(store)(take)
    assert error.value.code == "AUDIO_CORRUPT"


def test_an_oversized_original_is_permanent() -> None:
    store = MemoryStore()
    audio = b"\0" * (MAX_WAV_BYTES + 1)
    stored(store, audio)

    with pytest.raises(PermanentError) as error:
        cleaner(store)(take_stored(audio))
    assert error.value.code == "REQUEST_TOO_LARGE"


@pytest.mark.parametrize(
    ("audio", "code"),
    [
        (b"RIFF garbage that is not a wav file", "AUDIO_CORRUPT"),
        (tone_wav(0.1), "AUDIO_TOO_SHORT"),
        (tone_wav(1.0, 16_000), "AUDIO_FORMAT_UNSUPPORTED"),
    ],
)
def test_audio_the_service_cannot_clean_is_permanent(audio: bytes, code: str) -> None:
    store = MemoryStore()
    stored(store, audio)

    with pytest.raises(PermanentError) as error:
        cleaner(store)(take_stored(audio))
    assert error.value.code == code


def test_no_available_method_is_transient() -> None:
    store = MemoryStore()
    audio = take_wav()
    stored(store, audio)

    with pytest.raises(TransientError):
        cleaner(store, FakeDenoiser(available=False))(take_stored(audio))
