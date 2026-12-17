"""The FastAPI application: routes, error handlers and the request-id middleware."""

import logging
import uuid
from functools import partial
from typing import Any, cast

from fastapi import FastAPI, Request
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from audio_cleaning.api.errors import (
    ErrorObject,
    error_response,
    new_error,
)
from audio_cleaning.api.middleware import REQUEST_ID_HEADER, RequestIdMiddleware
from audio_cleaning.api.routes import create_router
from audio_cleaning.composition import build_registry
from audio_cleaning.config import Settings
from audio_cleaning.domain.errors import CleaningError, ErrorCode
from audio_cleaning.domain.registry import DenoiserRegistry
from audio_cleaning.domain.service import CleaningService
from audio_cleaning.observability import request_id_context

_logger = logging.getLogger(__name__)

_HTTP_STATUS_CODES: dict[int, ErrorCode] = {
    404: ErrorCode.RESOURCE_NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
}
"""The Starlette exceptions raised by the router that have a code of their own."""


def create_app(
    settings: Settings | None = None, registry: DenoiserRegistry | None = None
) -> FastAPI:
    """Wire the service together. Tests pass their own settings and denoisers."""
    settings = settings if settings is not None else Settings()
    registry = registry if registry is not None else build_registry()
    service = CleaningService(registry, settings.default_method)

    app = FastAPI(
        title="audio-cleaning-service", docs_url=None, redoc_url=None, openapi_url=None
    )
    app.include_router(create_router(service, settings))
    app.add_middleware(RequestIdMiddleware)
    app.add_exception_handler(CleaningError, partial(cleaning_error, settings))
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(Exception, internal_error)
    return app


def cleaning_error(settings: Settings, request: Request, exc: Exception) -> Response:
    error = cast(CleaningError, exc)
    _logger.info("Cleaning request rejected with code %s", error.code)
    detail = None
    if error.code == ErrorCode.REQUEST_TOO_LARGE:
        detail = f"The audio exceeds the limit of {settings.max_bytes} bytes."
    return error_response(
        [new_error(error.code, detail=detail, parameter=error.parameter)]
    )


def http_error(request: Request, exc: Exception) -> Response:
    failure = cast(StarletteHTTPException, exc)
    code = _HTTP_STATUS_CODES.get(failure.status_code)
    if code is None:
        return internal_error(request, exc)
    _logger.info("HTTP request rejected with code %s", code)
    return error_response(
        [new_error(code)],
        status=failure.status_code,
        headers=dict(failure.headers or {}),
    )


def internal_error(request: Request, _exc: Exception) -> Response:
    """A 500 with nothing but an error id; the exception is logged under that id."""
    error_id = str(uuid.uuid4())
    # Starlette handles unexpected exceptions outside the request middleware.
    request_id = request_id_of(request)
    token = request_id_context.set(request_id)
    try:
        _logger.error("HTTP request failed (error id %s)", error_id)
    finally:
        request_id_context.reset(token)
    response = error_response([ErrorObject(code=ErrorCode.INTERNAL_ERROR, id=error_id)])
    if request_id is not None:
        response.headers[REQUEST_ID_HEADER] = request_id
    return response


def request_id_of(request: Request) -> str | None:
    request_id: Any = getattr(request.state, "request_id", None)
    return request_id if isinstance(request_id, str) else None
