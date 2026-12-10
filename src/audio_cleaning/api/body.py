"""Reading a request body that may be too large, without holding more than the limit."""

from collections.abc import AsyncIterator

from audio_cleaning.domain.errors import CleaningError, ErrorCode


async def read_limited(chunks: AsyncIterator[bytes], max_bytes: int) -> bytes:
    """Concatenate `chunks` into up to `max_bytes`; stop at the first chunk
    that would cross the line.

    The remaining chunks are never pulled, so a client streaming an endless body
    cannot make the service read (or keep) more than the limit.
    """
    body = bytearray()
    async for chunk in chunks:
        if len(body) + len(chunk) > max_bytes:
            raise CleaningError(
                ErrorCode.REQUEST_TOO_LARGE, f"Request body exceeds {max_bytes} bytes"
            )
        body.extend(chunk)
    return bytes(body)
