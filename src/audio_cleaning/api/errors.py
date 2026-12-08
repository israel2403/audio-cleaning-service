"""JSON:API error documents (plan 03): `code`, `title` and `detail` are fixed
per code, and an `INTERNAL_ERROR` object carries only its id."""

import uuid
from dataclasses import dataclass
from typing import Any, Final

from fastapi.responses import JSONResponse
from starlette.responses import Response

from audio_cleaning.domain.errors import ErrorCode

JSON_API_MEDIA_TYPE: Final[str] = "application/vnd.api+json"
JSON_API_VERSION: Final[str] = "1.1"


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    """What every error object with a code has in common."""

    status: int
    title: str
    detail: str | None
    """`None` for `INTERNAL_ERROR`: its objects carry nothing but the error id."""


SPECS: Final[dict[ErrorCode, ErrorSpec]] = {
    ErrorCode.AUDIO_CORRUPT: ErrorSpec(
        422, "Corrupt audio", "Audio is not a complete, readable WAV file."
    ),
    ErrorCode.AUDIO_FORMAT_UNSUPPORTED: ErrorSpec(
        422,
        "Unsupported audio format",
        "Audio must be PCM 16-bit mono WAV at 44100 or 48000 Hz.",
    ),
    ErrorCode.AUDIO_TOO_LONG: ErrorSpec(
        422, "Audio too long", "Audio must be at most 30.5 seconds long."
    ),
    ErrorCode.AUDIO_TOO_SHORT: ErrorSpec(
        422, "Audio too short", "Audio must be at least 0.3 seconds long."
    ),
    ErrorCode.INTERNAL_ERROR: ErrorSpec(500, "Internal server error", None),
    ErrorCode.INVALID_VALUE: ErrorSpec(
        422,
        "Invalid value",
        "The value does not name a cleaning method that is available.",
    ),
    ErrorCode.METHOD_NOT_ALLOWED: ErrorSpec(
        405, "Method not allowed", "The HTTP method is not allowed on this path."
    ),
    ErrorCode.REQUEST_TOO_LARGE: ErrorSpec(
        413, "Request too large", "The audio exceeds the size limit of the service."
    ),
    ErrorCode.RESOURCE_NOT_FOUND: ErrorSpec(
        404, "Resource not found", "There is no resource at this path."
    ),
    ErrorCode.SERVICE_UNAVAILABLE: ErrorSpec(
        503, "Service unavailable", "The service cannot clean audio right now."
    ),
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: ErrorSpec(
        415, "Unsupported media type", "Use Content-Type audio/wav for the request."
    ),
    ErrorCode.UNSUPPORTED_QUERY_PARAMETER: ErrorSpec(
        400,
        "Unsupported query parameter",
        "This endpoint does not support the query parameter.",
    ),
}


@dataclass(frozen=True, slots=True)
class ErrorObject:
    """One member of a document's `errors` array."""

    code: ErrorCode
    id: str
    """A UUID per error; for `INTERNAL_ERROR` it is the only thing logged and sent."""

    detail: str | None = None
    parameter: str | None = None


def new_error(
    code: ErrorCode, *, detail: str | None = None, parameter: str | None = None
) -> ErrorObject:
    return ErrorObject(
        code=code, id=str(uuid.uuid4()), detail=detail, parameter=parameter
    )


def error_document(errors: list[ErrorObject]) -> dict[str, Any]:
    """A JSON:API document with only an `errors` array."""
    return {
        "errors": [_error_object(error) for error in errors],
        "jsonapi": {"version": JSON_API_VERSION},
    }


def error_response(
    errors: list[ErrorObject],
    *,
    status: int | None = None,
    headers: dict[str, str] | None = None,
) -> Response:
    """A JSON:API error document as a response, never to be cached."""
    spec = SPECS[errors[0].code]
    response_headers = {"Cache-Control": "no-store", **(headers or {})}
    return JSONResponse(
        error_document(errors),
        status_code=status if status is not None else spec.status,
        media_type=JSON_API_MEDIA_TYPE,
        headers=response_headers,
    )


def _error_object(error: ErrorObject) -> dict[str, Any]:
    spec = SPECS[error.code]
    document: dict[str, Any] = {
        "id": error.id,
        "status": str(spec.status),
        "code": str(error.code),
        "title": spec.title,
    }
    detail = error.detail if error.detail is not None else spec.detail
    if detail is not None:
        document["detail"] = detail
    if error.parameter is not None:
        document["source"] = {"parameter": error.parameter}
    return document
