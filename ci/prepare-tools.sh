#!/bin/sh
# Trivy, pinned by digest. Python and uv come from the Docker build, so the agent needs neither.
set -eu
mkdir -p .ci-tools build/ci-reports
if [ ! -x .ci-tools/trivy ]; then
    container=$(docker create aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36)
    trap 'docker rm -f "$container" >/dev/null 2>&1 || true' EXIT HUP INT TERM
    docker cp "$container:/usr/local/bin/trivy" .ci-tools/trivy
fi
.ci-tools/trivy --version
