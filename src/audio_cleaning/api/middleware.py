"""Gives every request a request id and every response the header that carries it."""

import logging
import re
import uuid
from typing import Final

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from audio_cleaning.observability import request_id_context

_logger = logging.getLogger(__name__)

REQUEST_ID_HEADER: Final[str] = "X-Request-Id"
_REQUEST_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"[A-Za-z0-9-]{8,64}")
"""Request ids are echoed into responses and logs, so only plain identifiers are."""


class RequestIdMiddleware:
    """Adds `X-Request-Id` to every response.

    The value is the request's own `X-Request-Id` when it is well-formed, and a new
    UUID otherwise. It is stored in the request's scope as `state.request_id` for the
    error handlers, which log it next to the error.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = _incoming_request_id(scope) or str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if REQUEST_ID_HEADER not in headers:
                    headers.append(REQUEST_ID_HEADER, request_id)
                if scope["path"] not in {"/health/live", "/health/ready"}:
                    _logger.info(
                        "HTTP request completed with status %d", message["status"]
                    )
            await send(message)

        token = request_id_context.set(request_id)
        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            request_id_context.reset(token)


def _incoming_request_id(scope: Scope) -> str | None:
    request_id = Headers(scope=scope).get(REQUEST_ID_HEADER)
    if request_id is not None and _REQUEST_ID_PATTERN.fullmatch(request_id):
        return request_id
    return None
