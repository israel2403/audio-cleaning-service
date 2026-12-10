"""Error codes shared with the other services and the error the domain raises."""

from enum import StrEnum


class ErrorCode(StrEnum):
    """JSON:API error codes this service returns (see plan 03 for the whole catalog)."""

    AUDIO_CORRUPT = "AUDIO_CORRUPT"
    AUDIO_FORMAT_UNSUPPORTED = "AUDIO_FORMAT_UNSUPPORTED"
    AUDIO_TOO_LONG = "AUDIO_TOO_LONG"
    AUDIO_TOO_SHORT = "AUDIO_TOO_SHORT"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    INVALID_VALUE = "INVALID_VALUE"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    UNSUPPORTED_QUERY_PARAMETER = "UNSUPPORTED_QUERY_PARAMETER"


class CleaningError(Exception):
    """A failure the API reports as one JSON:API error object.

    `message` is for logs and tests only: clients get the fixed detail of the code.
    `parameter` names the query parameter the error is about, when it is about one.
    """

    def __init__(
        self, code: ErrorCode, message: str = "", *, parameter: str | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.parameter = parameter
