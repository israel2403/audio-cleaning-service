# audio-cleaning-service

Internal service that removes noise from corpus recordings. It runs in two ways from
the same image:

- **Kafka worker** (`python -m audio_cleaning.worker`, what is deployed): cleans every
  take that recording-service stores and writes a cleaned copy next to the original.
  See [Kafka worker](#kafka-worker).
- **HTTP API** (`python -m audio_cleaning.main`): cleans one take per request in memory
  and stores nothing. It is never exposed through Kong.

The original recording is never modified.

Python 3.12, FastAPI, Uvicorn. Dependencies are managed with [uv](https://docs.astral.sh/uv/)
and pinned in `uv.lock`.

## Methods

A cleaning method is a class that implements the `Denoiser` protocol
(`src/audio_cleaning/domain/denoiser.py`) and is registered in
`src/audio_cleaning/composition.py`. Adding a method means adding one class there.

| Method | What it is | Default? |
|---|---|---|
| `deepfilternet3` | DeepFilterNet3, a trained speech-enhancement model, run at 48 kHz | Yes, when it can run |
| `noisereduce-sg` | Spectral gating with the `noisereduce` package in stationary mode: `n_std_thresh_stationary` 1.0 and `prop_decrease` 0.9, other settings as the library has them (see [its settings](#settings-of-noisereduce-sg)) | Fallback |

`deepfilternet3` needs a DeepFilterNet runtime (the `deepfilternet` package today).
Without one it reports itself as unavailable, the other method is used, and
`GET /v1/methods` says so. The runtime that is finally shipped is still to be decided.

When a request names no method, the service takes `CLEANING_DEFAULT_METHOD` if it can
run, otherwise the first available method in the order of the table.

### Settings of `noisereduce-sg`

`NoiseReduceDenoiser` calls `reduce_noise` with `stationary=True`,
`n_std_thresh_stationary=1.0` and `prop_decrease=0.9`
(`src/audio_cleaning/adapters/noisereduce_denoiser.py`); everything else is left at the
library defaults. In stationary mode the noise level of a frequency bin is its mean
level over the recording, and a bin counts as signal when it lies one standard
deviation above it.

Measured on the test signal (300 Hz plus harmonics in bursts, white noise) as
"SNR gain of the estimate / speech-band energy lost", both in dB, with the 100–4000 Hz
band of the clean signal as reference. The 3 s column was measured at 44.1 kHz, the
others at 48 kHz.

| Setting | 3 s at 5 dB SNR | 30.5 s at 5 dB SNR | 10 s at 15 dB SNR |
|---|---|---|---|
| Non-stationary, `prop_decrease` 0.9 (the library's default mode) | +9.1 / −5.6 | +8.6 / −10.1 | +14.0 / −5.4 |
| Stationary, `n_std_thresh_stationary` 1.0, `prop_decrease` 0.9 (in use) | +6.6 / −5.5 | +7.5 / −4.4 | +9.6 / −3.3 |

The stationary gate is used because:

- No setting raises the SNR estimate by 6 dB while losing at most 3 dB of the speech
  band at 5 dB SNR. The method is therefore a fallback, and `deepfilternet3` remains the
  path for quality.
- The non-stationary gate keeps only what stands far above each bin's long-term average,
  so on long takes it removes most of the steady harmonics of a voice (−10 dB).
- The stationary gate holds up better on long takes and at a higher SNR, and still gains
  at least 6 dB. Its gain is 1 to 2 dB lower at 44.1 kHz than at 48 kHz.

The tests in `tests/unit/test_noise_reduce_denoiser.py` keep both capture rates at 5 dB
SNR (gain of at least 6 dB, loss of at most 6 dB) and 48 kHz at 15 dB SNR (gain of at
least 6 dB, loss of at most 4 dB).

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
    {"type": "methods", "id": "noisereduce-sg", "attributes": {"version": "3.0.3-stationary-nstd-1.0-prop-0.9", "available": true}}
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

## Kafka worker

```text
recording.contributions ──TakeStored──▶ worker ──TakeCleaned──────────▶ audio.cleaned
        (recording-service outbox)        │    └─TakeCleaningFailed──▶ audio.cleaned.dlq
                                          ▼
              s3://recordings/original/aa/bb/<sha>.wav  (read)
              s3://cleaned/<method>/aa/bb/<sha>.wav      (write)
```

- Consumer group `audio-cleaning`. Other event types on the topic are skipped.
- The original is read by the hash in the event and checked against it before cleaning.
- The cleaned copy is PCM16 WAV with the take's sample rate. Its object metadata holds
  `source-sha256`, `method`, `method-version`, `sha256`, `duration-ms`, `snr-before-db`
  and `snr-after-db`.
- `TakeCleaned` (envelope version 1, key = contribution id) carries `contributionId`,
  `number`, `originalSha256`, `cleanedUri`, `cleanedSha256`, `method`, `methodVersion`,
  `durationMs`, `snrBeforeDb` and `snrAfterDb`.

**Delivery.** At least once: a message's offset is committed only after the broker
acknowledged what it produced. A replay finds the copy already in the bucket (same
source hash and method version) and does not clean it again. Its event id is derived
from the source event id and the method version, so a replayed `TakeCleaned` has the
same id and consumers drop it as a duplicate.

**Failures.**

| Failure | What happens |
|---|---|
| Event is not valid JSON or lacks fields | `TakeCleaningFailed` code `INVALID_EVENT` to the DLQ |
| Original missing, wrong hash, too large, not a supported WAV, too short or too long | DLQ at once, with the service's error code (`RESOURCE_NOT_FOUND`, `AUDIO_CORRUPT`, …) |
| Storage unreachable, refusing or failing; no cleaning method available | The same message is read again after 2, 4, 8 … 60 s, without limit; nothing goes to the DLQ |
| Any other error | 3 attempts (1 s and 4 s apart), then DLQ with `INTERNAL_ERROR` |
| Broker does not acknowledge the output | The message is read again; nothing is committed |

A DLQ record names the source position (topic, partition, offset), the source event id,
the contribution, the take number and the original hash, never the audio or the raw
message.

**Settings** (`CLEANING_WORKER_*`; credentials only from mounted files):

| Variable | Default |
|---|---|
| `KAFKA_BOOTSTRAP` | required |
| `KAFKA_SECURITY_PROTOCOL` | `SSL` (mTLS with `/etc/kafka-client/{ca.crt,user.crt,user.key}`); `PLAINTEXT` only for local tests |
| `KAFKA_GROUP`, `SOURCE_TOPIC`, `OUTPUT_TOPIC`, `DLQ_TOPIC` | `audio-cleaning`, `recording.contributions`, `audio.cleaned`, `audio.cleaned.dlq` |
| `S3_ENDPOINT` | required |
| `S3_REGION` | `us-east-1` (path-style addressing) |
| `S3_ACCESS_KEY_PATH`, `S3_SECRET_KEY_PATH` | `/etc/s3-client/accessKey`, `/etc/s3-client/secretKey` |
| `ORIGINALS_BUCKET`, `CLEANED_BUCKET` | `recordings`, `cleaned` |
| `METHOD` | unset: the first available method |
| `HEARTBEAT_PATH` | `/tmp/worker-heartbeat`, touched at least every 5 s; probes check its age |

The client certificate is used because librdkafka's SCRAM-SHA-512 login is refused by
the platform broker while certificates work.

## Running

```sh
uv sync
uv run python -m audio_cleaning.main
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
docker run --rm -p 8080:8080 audio-cleaning-service:dev           # HTTP API
docker build --target test .                                     # lint, types, tests (as CI)
```

The worker runs the same image with the command `python -m audio_cleaning.worker`.

The image is `python:3.12-slim` with the dependencies from `uv.lock`, runs as user
`app` (uid 10001) and starts Uvicorn with 2 workers on port 8080. Its health check calls
`/health/live`. `OPENSSL_FORCE_FIPS_MODE=0` is set because the host runs OpenSSL in FIPS
mode and this service does no cryptography. It is about 540 MB, most of it libraries
that `noisereduce` pulls in (matplotlib among them) and this service never calls.

## Limits worth knowing

- **`noisereduce-sg` is a fallback, not the path for quality.** It raises the SNR
  estimate but lowers the energy of the voice itself by several dB; the numbers are in
  [its settings](#settings-of-noisereduce-sg).
- **One request at a time per worker is not enforced yet.** A worker that is given many
  concurrent requests cleans them in parallel threads, each with its own memory.
- The `Accept` header is not negotiated; the two endpoints that return JSON:API always
  return `application/vnd.api+json`.

## Structured logs

The server writes one JSON object per line with `@timestamp`, `log.level`,
`message`, `service.name`, and the `request.id` when handling a request. Set
`LOG_ENVIRONMENT` to identify the deployment. Incoming requests echo a
validated or generated `X-Request-Id`. Server access messages use the status
only and omit paths, query strings, headers and audio.

The worker logs the contribution id, take number, method, SNR and error code of each
take, never audio, object contents or raw messages. librdkafka's own messages go
through the same JSON formatter (logger `librdkafka`).

## CI

`Jenkinsfile` (job `audio-cleaning-service-ci`): Trivy scan of the sources and
`uv.lock`, the Dockerfile `test` stage (ruff, mypy, pytest), the image build, a Trivy
image scan and `ci/smoke-test.sh` (API ready; the worker keeps running with no broker).
On `main` it pushes `israelhf24/audio-cleaning-service` and starts
`staging/audio-cleaning-service-promote` (`Jenkinsfile.staging`), which rolls the
worker in namespace `audio-cleaning` to the verified digest and rolls back on failure.
GitHub runs the same `test` stage on pull requests.
