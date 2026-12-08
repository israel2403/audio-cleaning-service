"""The endpoints: clean a WAV, list the methods, report liveness and readiness."""

from typing import Final

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from audio_cleaning.adapters.wav_io import decode_wav, encode_wav
from audio_cleaning.api.body import read_limited
from audio_cleaning.api.errors import (
    JSON_API_MEDIA_TYPE,
    error_response,
    new_error,
)
from audio_cleaning.config import Settings
from audio_cleaning.domain.errors import CleaningError, ErrorCode
from audio_cleaning.domain.service import CleaningResult, CleaningService

WAV_MEDIA_TYPE: Final[str] = "audio/wav"
_METHOD_PARAMETER: Final[str] = "method"
_ALLOWED_PARAMETERS: Final[frozenset[str]] = frozenset({_METHOD_PARAMETER})
_METHODS_RESOURCE_TYPE: Final[str] = "methods"


def create_router(service: CleaningService, settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.post("/v1/cleanings")
    async def clean(request: Request) -> Response:
        """Clean the `audio/wav` body; the cleaned WAV comes back with metrics
        in the response headers."""
        _check_media_type(request.headers.get("content-type"))
        method = _requested_method(request)
        body = await read_limited(request.stream(), settings.max_bytes)
        result = await run_in_threadpool(_clean, service, body, method)
        return Response(
            content=encode_wav(result.clip),
            media_type=WAV_MEDIA_TYPE,
            headers=_headers(result),
        )

    @router.get("/v1/methods")
    async def methods() -> Response:
        """The cleaning methods of this deployment and whether each one can run."""
        data = [
            {
                "type": _METHODS_RESOURCE_TYPE,
                "id": denoiser.name,
                "attributes": {
                    "version": denoiser.version,
                    "available": denoiser.available(),
                },
            }
            for denoiser in service.registry.denoisers
        ]
        return JSONResponse(
            {"data": data, "jsonapi": {"version": "1.1"}},
            media_type=JSON_API_MEDIA_TYPE,
        )

    @router.get("/health/live")
    async def live() -> Response:
        """The process answers; it says nothing about the methods."""
        return JSONResponse({"status": "ok"})

    @router.get("/health/ready")
    async def ready() -> Response:
        """Ready once at least one cleaning method can run in this process."""
        if not service.registry.any_available():
            return error_response([new_error(ErrorCode.SERVICE_UNAVAILABLE)])
        return JSONResponse({"status": "ok"})

    return router


def _clean(service: CleaningService, body: bytes, method: str | None) -> CleaningResult:
    return service.clean(decode_wav(body), method)


def _check_media_type(content_type: str | None) -> None:
    essence = (content_type or "").split(";", 1)[0].strip().lower()
    if essence != WAV_MEDIA_TYPE:
        raise CleaningError(
            ErrorCode.UNSUPPORTED_MEDIA_TYPE, f"Content-Type must be {WAV_MEDIA_TYPE}"
        )


def _requested_method(request: Request) -> str | None:
    unsupported = sorted(set(request.query_params) - _ALLOWED_PARAMETERS)
    if unsupported:
        raise CleaningError(
            ErrorCode.UNSUPPORTED_QUERY_PARAMETER,
            f"Unsupported query parameter {unsupported[0]!r}",
            parameter=unsupported[0],
        )
    return request.query_params.get(_METHOD_PARAMETER)


def _headers(result: CleaningResult) -> dict[str, str]:
    return {
        "X-Method": result.method,
        "X-Method-Version": result.method_version,
        "X-Snr-Before-Db": _decibels(result.snr_before_db),
        "X-Snr-After-Db": _decibels(result.snr_after_db),
        "Cache-Control": "no-store",
    }


def _decibels(value: float) -> str:
    return f"{value:.2f}"
