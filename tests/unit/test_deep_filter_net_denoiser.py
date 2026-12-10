import sys
import types
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from audio_cleaning.adapters.deepfilternet_denoiser import (
    UNAVAILABLE_VERSION,
    DeepFilterNetDenoiser,
    _load_runtime,
)
from audio_cleaning.domain.audio import AudioClip
from audio_cleaning.domain.denoiser import Denoiser
from audio_cleaning.domain.errors import CleaningError, ErrorCode

MODEL_SAMPLE_RATE = 48_000


class FakeRuntime:
    """An enhancement runtime that halves the samples and remembers what it got."""

    version = "0.5.6-test"

    def __init__(self) -> None:
        self.received: NDArray[np.float32] | None = None

    def enhance(self, samples: NDArray[np.float32]) -> NDArray[np.float32]:
        self.received = samples
        return samples * 0.5


@pytest.fixture
def no_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make importing the runtime fail, whether or not it is installed."""
    monkeypatch.setitem(sys.modules, "df.enhance", None)


def tone(duration_s: float, sample_rate: int) -> AudioClip:
    time = np.arange(int(duration_s * sample_rate)) / sample_rate
    return AudioClip(np.sin(2 * np.pi * 300 * time).astype(np.float32), sample_rate)


def test_is_unavailable_without_a_runtime(no_runtime: None) -> None:
    denoiser = DeepFilterNetDenoiser()

    assert isinstance(denoiser, Denoiser)
    assert denoiser.name == "deepfilternet3"
    assert denoiser.available() is False
    assert denoiser.version == UNAVAILABLE_VERSION


def test_cleaning_without_a_runtime_is_an_error(no_runtime: None) -> None:
    with pytest.raises(CleaningError) as failure:
        DeepFilterNetDenoiser().clean(tone(0.3, MODEL_SAMPLE_RATE))

    assert failure.value.code == ErrorCode.SERVICE_UNAVAILABLE


def install_runtime(monkeypatch: pytest.MonkeyPatch, init_df: Any) -> None:
    module = types.ModuleType("df.enhance")
    module.init_df = init_df
    module.enhance = lambda *args: None
    monkeypatch.setitem(sys.modules, "df", types.ModuleType("df"))
    monkeypatch.setitem(sys.modules, "df.enhance", module)


def test_a_runtime_whose_model_does_not_load_leaves_the_method_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_init(*args: Any) -> None:
        raise RuntimeError("weights are missing")

    install_runtime(monkeypatch, broken_init)

    assert DeepFilterNetDenoiser().available() is False


def test_a_runtime_that_loads_its_model_is_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def init_df(*args: Any) -> tuple[object, object, int]:
        return object(), object(), MODEL_SAMPLE_RATE

    install_runtime(monkeypatch, init_df)

    assert _load_runtime() is not None
    assert DeepFilterNetDenoiser().available() is True


def test_reports_the_version_of_its_runtime() -> None:
    denoiser = DeepFilterNetDenoiser(FakeRuntime())

    assert denoiser.available() is True
    assert denoiser.version == "0.5.6-test"


@pytest.mark.parametrize("sample_rate", [44_100, 48_000])
def test_processes_at_48_khz_and_gives_back_the_input_rate_and_length(
    sample_rate: int,
) -> None:
    runtime = FakeRuntime()
    clip = tone(0.5, sample_rate)

    cleaned = DeepFilterNetDenoiser(runtime).clean(clip)

    assert runtime.received is not None
    assert runtime.received.dtype == np.float32
    expected = clip.num_frames * MODEL_SAMPLE_RATE / sample_rate
    assert runtime.received.shape[0] == pytest.approx(expected, abs=2)
    assert cleaned.sample_rate == sample_rate
    assert cleaned.num_frames == clip.num_frames
    np.testing.assert_allclose(
        cleaned.samples[480:-480], (clip.samples * 0.5)[480:-480], atol=0.01
    )
