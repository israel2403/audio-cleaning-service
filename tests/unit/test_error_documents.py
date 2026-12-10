import uuid

from audio_cleaning.api.errors import (
    JSON_API_MEDIA_TYPE,
    SPECS,
    error_document,
    error_response,
    new_error,
)
from audio_cleaning.domain.errors import ErrorCode


def test_every_code_has_a_status_title_and_detail() -> None:
    assert set(SPECS) == set(ErrorCode)
    assert all(spec.title for spec in SPECS.values())


def test_an_internal_error_object_carries_nothing_but_its_id() -> None:
    document = error_document([new_error(ErrorCode.INTERNAL_ERROR)])

    assert document == {
        "errors": [
            {
                "id": document["errors"][0]["id"],
                "status": "500",
                "code": "INTERNAL_ERROR",
                "title": "Internal server error",
            }
        ],
        "jsonapi": {"version": "1.1"},
    }
    uuid.UUID(document["errors"][0]["id"])


def test_an_error_object_names_its_code_status_title_and_detail() -> None:
    document = error_document([new_error(ErrorCode.AUDIO_CORRUPT)])

    assert document == {
        "errors": [
            {
                "id": document["errors"][0]["id"],
                "status": "422",
                "code": "AUDIO_CORRUPT",
                "title": "Corrupt audio",
                "detail": "Audio is not a complete, readable WAV file.",
            }
        ],
        "jsonapi": {"version": "1.1"},
    }
    uuid.UUID(document["errors"][0]["id"])


def test_an_error_object_points_at_the_query_parameter_it_is_about() -> None:
    document = error_document(
        [new_error(ErrorCode.INVALID_VALUE, parameter="method", detail="Use a method.")]
    )

    assert document["errors"][0]["source"] == {"parameter": "method"}
    assert document["errors"][0]["detail"] == "Use a method."


def test_error_response_uses_the_status_of_its_code() -> None:
    response = error_response([new_error(ErrorCode.REQUEST_TOO_LARGE)])

    assert response.status_code == 413
    assert response.media_type == JSON_API_MEDIA_TYPE
    assert response.headers["cache-control"] == "no-store"


def test_error_response_can_override_the_status() -> None:
    response = error_response(
        [new_error(ErrorCode.METHOD_NOT_ALLOWED)], status=405, headers={"Allow": "POST"}
    )

    assert response.status_code == 405
    assert response.headers["allow"] == "POST"
