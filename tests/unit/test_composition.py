import pytest

from audio_cleaning.composition import build_registry


@pytest.fixture
def no_deepfilternet_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make importing the DeepFilterNet runtime fail, installed or not."""
    import sys

    monkeypatch.setitem(sys.modules, "df.enhance", None)


def test_registers_deepfilternet_first_and_noisereduce_second(
    no_deepfilternet_runtime: None,
) -> None:
    assert [denoiser.name for denoiser in build_registry().denoisers] == [
        "deepfilternet3",
        "noisereduce-sg",
    ]


def test_noisereduce_is_the_default_while_the_model_cannot_run(
    no_deepfilternet_runtime: None,
) -> None:
    default = build_registry().default()

    assert default is not None
    assert default.name == "noisereduce-sg"
