# Build stage: uv installs exactly what uv.lock pins into /app/.venv.
FROM python:3.12-slim AS build

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /uvx /bin/

WORKDIR /app

# Dependencies first, so the layer survives changes to the service's own code.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY README.md ./
RUN uv sync --frozen --no-dev --no-editable


# Test stage (CI only): lint, strict types and the test suite, with the dev tools.
FROM build AS test
ENV OPENSSL_FORCE_FIPS_MODE=0
COPY tests ./tests
RUN uv sync --frozen --no-editable \
    && uv run --no-sync ruff check . \
    && uv run --no-sync ruff format --check . \
    && uv run --no-sync mypy --strict src \
    && uv run --no-sync pytest -q -p no:cacheprovider --cov=audio_cleaning --cov-report=term


# Runtime stage: the base image plus the virtual environment.
FROM python:3.12-slim

# The build host runs OpenSSL in FIPS mode, where Python's ssl module refuses to
# start. Python's ssl module is not used for anything here (the worker's Kafka TLS
# goes through librdkafka's own OpenSSL), so the mode is switched off.
ENV OPENSSL_FORCE_FIPS_MODE=0 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Debian security fixes released after the base image was built.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app
WORKDIR /app
COPY --from=build /app/.venv ./.venv

USER 10001:10001
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/live', timeout=2)"]

# The HTTP API by default; the Kafka worker runs the same image with
# `python -m audio_cleaning.worker`.
CMD ["/app/.venv/bin/python", "-m", "audio_cleaning.main"]
