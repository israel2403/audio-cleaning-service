"""Synthetic audio for the tests. Everything is generated here; nothing was recorded."""

import io

import numpy as np
import soundfile as sf
from numpy.typing import NDArray

F0_HZ = 300
HARMONICS = 10
BURST_SECONDS = 0.25
PAUSE_SECONDS = 0.65
RAMP_SECONDS = 0.01
PEAK = 0.5
SPEECH_BAND_HZ = (100, 4000)


def harmonic_bursts(
    duration_s: float, sample_rate: int
) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    """A "voiced" signal: 300 Hz plus nine harmonics, on for 250 ms every 900 ms.

    The pauses make some frames loud and others quiet, which is what the SNR
    estimator needs to tell speech from noise. Returns the signal, scaled to a peak
    of 0.5, and a mask that is true for the samples inside a burst.
    """
    time = np.arange(int(duration_s * sample_rate)) / sample_rate
    signal = np.zeros(time.shape)
    for harmonic in range(1, HARMONICS + 1):
        signal += np.sin(2 * np.pi * F0_HZ * harmonic * time) / harmonic
    signal *= _gate(time)
    return (PEAK * signal / np.abs(signal).max()).astype(np.float32), _gate(time) >= 1.0


def with_white_noise(
    signal: NDArray[np.float32],
    voiced: NDArray[np.bool_],
    snr_db: float,
    seed: int = 2,
) -> NDArray[np.float32]:
    """The signal under Gaussian white noise at `snr_db` below its voiced power."""
    rng = np.random.default_rng(seed)
    speech_power = float(np.mean(np.square(signal[voiced].astype(np.float64))))
    noise = rng.standard_normal(signal.shape[0]) * np.sqrt(
        speech_power / 10 ** (snr_db / 10)
    )
    return (signal + noise.astype(np.float32)).astype(np.float32)


def wav_bytes(
    samples: NDArray[np.float32],
    sample_rate: int,
    subtype: str = "PCM_16",
    format: str = "WAV",
) -> bytes:
    buffer = io.BytesIO()
    sf.write(buffer, samples, sample_rate, subtype=subtype, format=format)
    return buffer.getvalue()


def band_energy_db(samples: NDArray[np.float32], sample_rate: int) -> float:
    """Energy of `samples` between 100 Hz and 4000 Hz, in dB."""
    spectrum = np.fft.rfft(samples.astype(np.float64))
    frequencies = np.fft.rfftfreq(samples.shape[0], 1 / sample_rate)
    low, high = SPEECH_BAND_HZ
    return float(
        10
        * np.log10(
            np.sum(np.abs(spectrum[(low <= frequencies) & (frequencies <= high)]) ** 2)
        )
    )


def speech_band_loss_db(
    reference: NDArray[np.float32],
    output: NDArray[np.float32],
    voiced: NDArray[np.bool_],
    sample_rate: int,
) -> float:
    """How much of the reference's speech-band energy the output has lost, in dB."""
    return band_energy_db(output[voiced], sample_rate) - band_energy_db(
        reference[voiced], sample_rate
    )


def _gate(time: NDArray[np.float64]) -> NDArray[np.float64]:
    phase = np.mod(time, BURST_SECONDS + PAUSE_SECONDS)
    gate = np.zeros(time.shape)
    gate[phase < BURST_SECONDS] = 1.0
    rising = phase < RAMP_SECONDS
    gate[rising] = 0.5 - 0.5 * np.cos(np.pi * phase[rising] / RAMP_SECONDS)
    falling = (phase >= BURST_SECONDS) & (phase < BURST_SECONDS + RAMP_SECONDS)
    gate[falling] = 0.5 + 0.5 * np.cos(
        np.pi * (phase[falling] - BURST_SECONDS) / RAMP_SECONDS
    )
    return gate


def tone_wav(duration_s: float, sample_rate: int = 48_000, **options: object) -> bytes:
    """A WAV of a 300 Hz tone at half full scale, in any format `soundfile` writes."""
    time = np.arange(int(duration_s * sample_rate)) / sample_rate
    samples = (0.5 * np.sin(2 * np.pi * F0_HZ * time)).astype(np.float32)
    return wav_bytes(samples, sample_rate, **options)  # type: ignore[arg-type]
