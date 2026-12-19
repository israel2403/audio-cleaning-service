#!/bin/sh
# Starts the built image hardened as in the cluster (read-only, no capabilities):
# - the HTTP API must report ready and list a usable method;
# - the Kafka worker must start and keep running while its broker is unreachable
#   (it retries instead of exiting), and refresh its heartbeat file.
set -eu
: "${IMAGE_REF:?Set IMAGE_REF}"
curl_image=docker.io/curlimages/curl:8.17.0@sha256:935d9100e9ba842cdb060de42472c7ca90cfe9a7c96e4dacb55e79e560b3ff40
run_id="audio-cleaning-smoke-${BUILD_NUMBER:-local}-$$"
api="$run_id-api"
worker="$run_id-worker"
mkdir -p build/ci-reports
cleanup() {
    docker logs "$api" >build/ci-reports/smoke-api.log 2>&1 || true
    docker logs "$worker" >build/ci-reports/smoke-worker.log 2>&1 || true
    docker rm -fv "$api" "$worker" >/dev/null 2>&1 || true
    docker network rm "$run_id" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
hardened="--read-only --tmpfs /tmp:rw,nosuid,size=64m --cap-drop ALL --security-opt no-new-privileges:true"
docker network create "$run_id" >/dev/null
# shellcheck disable=SC2086
docker run -d --name "$api" --network "$run_id" --network-alias api $hardened "$IMAGE_REF" >/dev/null
docker run --rm --network "$run_id" "$curl_image" \
    --fail --silent --show-error --retry 30 --retry-all-errors --retry-delay 2 \
    --retry-max-time 90 http://api:8080/v1/methods >build/ci-reports/smoke-methods.json
grep -q '"available"[[:space:]]*:[[:space:]]*true' build/ci-reports/smoke-methods.json

# Throwaway S3 credentials: the worker only reads them from files.
# shellcheck disable=SC2086
docker run -d --name "$worker" --network "$run_id" $hardened \
    -e CLEANING_WORKER_KAFKA_BOOTSTRAP=kafka.invalid:9092 \
    -e CLEANING_WORKER_KAFKA_SECURITY_PROTOCOL=PLAINTEXT \
    -e CLEANING_WORKER_S3_ENDPOINT=http://s3.invalid:8333 \
    -e CLEANING_WORKER_S3_ACCESS_KEY_PATH=/tmp/accessKey \
    -e CLEANING_WORKER_S3_SECRET_KEY_PATH=/tmp/secretKey \
    --entrypoint /bin/sh "$IMAGE_REF" -c \
    'printf smoke >/tmp/accessKey && printf smoke >/tmp/secretKey && exec /app/.venv/bin/python -m audio_cleaning.worker' >/dev/null
sleep 15
[ "$(docker inspect --format '{{.State.Running}}' "$worker")" = true ] || { echo 'The worker exited' >&2; exit 1; }
docker logs "$worker" 2>&1 | grep -q 'Worker started'
docker exec "$worker" /app/.venv/bin/python -c \
    'import os, sys, time; sys.exit(time.time() - os.path.getmtime("/tmp/worker-heartbeat") > 10)'
