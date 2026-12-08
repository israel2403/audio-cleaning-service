# audio-cleaning-service

Internal service that removes noise from corpus recordings. It is called only by
recording-service, inside the cluster (there is no Kong route to it). The service is
stateless: a request's audio is cleaned in memory and never written anywhere, and the
original recording is never modified.

Python 3.12, FastAPI, Uvicorn. Dependencies are managed with [uv](https://docs.astral.sh/uv/)
and pinned in `uv.lock`.

## Methods

A cleaning method is a class that implements the `Denoiser` protocol
(`src/audio_cleaning/domain/denoiser.py`) and is registered in
`src/audio_cleaning/composition.py`. Adding a method means adding one class there.

| Method | What it is | Default? |
|---|---|---|
| `deepfilternet3` | DeepFilterNet3, a trained speech-enhancement model, run at 48 kHz | Yes, when it can run |
| `noisereduce-sg` | Spectral gating with the `noisereduce` package: non-stationary mode, `prop_decrease` 0.9, other settings as the library has them | Fallback |

`deepfilternet3` needs a DeepFilterNet runtime (the `deepfilternet` package today).
Without one it reports itself as unavailable, the other method is used, and
`GET /v1/methods` says so. The runtime that is finally shipped is still to be decided.

When a request names no method, the service takes `CLEANING_DEFAULT_METHOD` if it can
run, otherwise the first available method in the order of the table.

## API

### `POST /v1/cleanings?method=<name>`

Cleans one take. `method` is optional (see above).

Request:

- `Content-Type: audio/wav`
- Body: PCM 16-bit WAV, mono, 44 100 or 48 000 Hz, 0.3 to 30.5 seconds, at most 8 MiB.

Response `200`, `Content-Type: audio/wav`: the cleaned take as PCM16 WAV with the
sample rate and length (within one frame) of the request, plus:

| Header | Content |
|---|---|
| `X-Method` | Name of the method used |
| `X-Method-Version` | Version of the method, for reproducibility (library version and settings) |
| `X-Snr-Before-Db` | Estimated signal-to-noise ratio of the input |
| `X-Snr-After-Db` | Estimated signal-to-noise ratio of the output |
| `X-Request-Id` | See below |

The SNR estimate is energy based: the loudest 30 % of 20 ms frames count as speech and
the quietest 20 % as noise. It therefore assumes the take has pauses, and it measures
how well speech stands out from the pauses rather than the noise under the speech.

### `GET /v1/methods`

A JSON:API document with one `methods` resource per method:

```json
{
  "data": [
    {"type": "methods", "id": "deepfilternet3", "attributes": {"version": "unavailable", "available": false}},
    {"type": "methods", "id": "noisereduce-sg", "attributes": {"version": "3.0.3-non-stationary-prop-decrease-0.9", "available": true}}
  ],
  "jsonapi": {"version": "1.1"}
}
```

### `GET /health/live` and `GET /health/ready`

Both answer `200 {"status": "ok"}`. Readiness answers `503 SERVICE_UNAVAILABLE` while no
method can run, so a worker that has no model never receives traffic.

### Errors

Every error is a JSON:API document (`application/vnd.api+json`) with `code`, `title`,
`detail` and a per-error `id`; `detail` is the same for a given code.

| Situation | Status | `code` |
|---|---|---|
| Another `Content-Type` than `audio/wav` | 415 | `UNSUPPORTED_MEDIA_TYPE` |
| Body over the size limit | 413 | `REQUEST_TOO_LARGE` |
| Not a WAV, not PCM 16-bit, not mono, or another sample rate | 422 | `AUDIO_FORMAT_UNSUPPORTED` |
| Unreadable file, or a file shorter than its header announces | 422 | `AUDIO_CORRUPT` |
| Shorter than 0.3 s | 422 | `AUDIO_TOO_SHORT` |
| Longer than 30.5 s | 422 | `AUDIO_TOO_LONG` |
| Unknown or unavailable `method` (`source.parameter` is `method`) | 422 | `INVALID_VALUE` |
| Unknown query parameter (`source.parameter` names it) | 400 | `UNSUPPORTED_QUERY_PARAMETER` |
| No method can run | 503 | `SERVICE_UNAVAILABLE` |
| Any other failure | 500 | `INTERNAL_ERROR`, with only the error `id`; the cause is logged under it |

Unknown paths answer `404 RESOURCE_NOT_FOUND`, wrong HTTP methods `405 METHOD_NOT_ALLOWED`.
Bodies are never logged.

### Request ids

Every response carries `X-Request-Id`. When the request has one that is a plain
identifier (`[A-Za-z0-9._:-]{1,128}`), it is echoed; otherwise a UUID is generated.
Errors are logged together with the request id.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `CLEANING_MAX_BYTES` | `8388608` | Largest request body accepted |
| `CLEANING_DEFAULT_METHOD` | unset | Method for requests that name none |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |

## Running

```sh
uv sync
uv run uvicorn audio_cleaning.main:app --host 0.0.0.0 --port 8080
curl -sS -D - -H 'Content-Type: audio/wav' --data-binary @take.wav \
  'http://127.0.0.1:8080/v1/cleanings?method=noisereduce-sg' -o cleaned.wav
```

## Tests and checks

```sh
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy --strict src
uv run pytest -q --cov=audio_cleaning --cov-report=term-missing
```

All audio in the tests is generated with numpy (`tests/synth.py`); no recording is in
the repository. Coverage must stay at 85 % or more.

## Container

```sh
docker build -t audio-cleaning-service:dev .
docker run --rm -p 8080:8080 audio-cleaning-service:dev
```

The image is `python:3.12-slim` with the dependencies from `uv.lock`, runs as user
`app` (uid 10001) and starts Uvicorn with 2 workers on port 8080. Its health check calls
`/health/live`. `OPENSSL_FORCE_FIPS_MODE=0` is set because the host runs OpenSSL in FIPS
mode and this service does no cryptography. It is about 540 MB, most of it libraries
that `noisereduce` pulls in (matplotlib among them) and this service never calls.

## Limits worth knowing

- **`noisereduce-sg` attenuates harmonic speech.** Its gate keeps only what stands far
  above each frequency bin's long-term average. On a synthetic voiced signal (300 Hz plus
  harmonics in bursts, white noise at 5 dB SNR) it raises the SNR estimate by 8 to 13 dB
  but removes 4 to 10 dB of the signal's energy in 100–4000 Hz; the loss grows with the
  length of the take. The test that asks for at most 3 dB is kept as an expected failure
  (`tests/unit/test_noise_reduce_denoiser.py`) until the method's settings or that
  threshold are decided.
- **One request at a time per worker is not enforced yet.** A worker that is given many
  concurrent requests cleans them in parallel threads, each with its own memory.
- The `Accept` header is not negotiated; the two endpoints that return JSON:API always
  return `application/vnd.api+json`.
