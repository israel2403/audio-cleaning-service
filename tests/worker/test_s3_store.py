from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from moto import mock_aws

from audio_cleaning.adapters.s3_store import S3ObjectStore
from audio_cleaning.worker.clean_take import TransientError


@pytest.fixture
def client() -> Iterator[Any]:
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="recordings")
        s3.create_bucket(Bucket="cleaned")
        yield s3


def test_reads_writes_and_heads_objects_with_metadata(client: Any) -> None:
    store = S3ObjectStore(client)
    client.put_object(Bucket="recordings", Key="original/a.wav", Body=b"take")

    store.put("cleaned", "m/a.wav", b"clean", {"Method": "m", "sha256": "x"})

    assert store.get("recordings", "original/a.wav") == b"take"
    assert store.get("cleaned", "m/a.wav") == b"clean"
    head = store.head("cleaned", "m/a.wav")
    assert head is not None
    assert head.metadata == {"method": "m", "sha256": "x"}


def test_missing_objects_are_none(client: Any) -> None:
    store = S3ObjectStore(client)

    assert store.get("recordings", "nope.wav") is None
    assert store.head("cleaned", "nope.wav") is None


def test_reads_stop_one_byte_past_the_limit(client: Any) -> None:
    client.put_object(Bucket="recordings", Key="big.wav", Body=b"x" * 100)

    assert S3ObjectStore(client, max_bytes=10).get("recordings", "big.wav") == b"x" * 11


class Failing:
    """A client whose every call fails like an unreachable or refusing S3."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def __getattr__(self, name: str) -> Any:
        def fail(**_: Any) -> Any:
            raise self.error

        return fail


@pytest.mark.parametrize(
    "error",
    [
        EndpointConnectionError(endpoint_url="http://storage:8333"),
        ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject"),
        ClientError({"Error": {"Code": "500"}}, "GetObject"),
    ],
)
def test_other_failures_are_transient(error: Exception) -> None:
    store = S3ObjectStore(Failing(error))

    with pytest.raises(TransientError):
        store.get("recordings", "a.wav")
    with pytest.raises(TransientError):
        store.head("cleaned", "a.wav")
    with pytest.raises(TransientError):
        store.put("cleaned", "a.wav", b"x", {})


def test_connect_builds_a_path_style_client() -> None:
    store = S3ObjectStore.connect("http://storage:8333", "us-east-1", "id", "secret")

    assert store._client.meta.config.s3["addressing_style"] == "path"
