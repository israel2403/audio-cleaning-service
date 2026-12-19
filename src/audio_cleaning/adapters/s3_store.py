"""S3 (SeaweedFS) as the worker's `ObjectStore`.

Missing objects are `None`; every other failure is a `TransientError`, so a storage
outage or a wrong credential pauses the worker instead of dead-lettering takes.
"""

from typing import Any, Final

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from audio_cleaning.adapters.wav_io import MAX_WAV_BYTES
from audio_cleaning.worker.clean_take import StoredObject, TransientError

_MISSING: Final[frozenset[str]] = frozenset({"404", "NoSuchKey", "NotFound"})


class S3ObjectStore:
    def __init__(self, client: Any, max_bytes: int = MAX_WAV_BYTES) -> None:
        self._client = client
        self._max_bytes = max_bytes

    @classmethod
    def connect(
        cls, endpoint: str, region: str, access_key: str, secret_key: str
    ) -> "S3ObjectStore":
        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            region_name=region,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(
                s3={"addressing_style": "path"},
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=30,
            ),
        )
        return cls(client)

    def get(self, bucket: str, key: str) -> bytes | None:
        try:
            response = self._client.get_object(Bucket=bucket, Key=key)
            body = response["Body"]
            try:
                # One byte over the limit is enough to know the take is too large.
                data: bytes = body.read(self._max_bytes + 1)
            finally:
                body.close()
            return data
        except ClientError as exc:
            if _code(exc) in _MISSING:
                return None
            raise TransientError("Storage read failed") from exc
        except BotoCoreError as exc:
            raise TransientError("Storage read failed") from exc

    def head(self, bucket: str, key: str) -> StoredObject | None:
        try:
            response = self._client.head_object(Bucket=bucket, Key=key)
        except ClientError as exc:
            if _code(exc) in _MISSING:
                return None
            raise TransientError("Storage lookup failed") from exc
        except BotoCoreError as exc:
            raise TransientError("Storage lookup failed") from exc
        metadata = response.get("Metadata") or {}
        return StoredObject({str(k).lower(): str(v) for k, v in metadata.items()})

    def put(self, bucket: str, key: str, data: bytes, metadata: dict[str, str]) -> None:
        try:
            self._client.put_object(
                Bucket=bucket,
                Key=key,
                Body=data,
                ContentType="audio/wav",
                Metadata=metadata,
            )
        except (ClientError, BotoCoreError) as exc:
            raise TransientError("Storage write failed") from exc


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))
