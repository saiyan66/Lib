import os
from base64 import b64encode
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
from typing import BinaryIO

from boto3.session import Session
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.catalog.models import DocumentVersion

BUCKET = os.environ.get("DOCUMENT_BUCKET", "libby-documents")
MAX_PDF_BYTES = 10 * 1024 * 1024


class StorageUnavailable(Exception):
    pass


@lru_cache(maxsize=1)
def s3_client():
    return Session().client(
        "s3",
        endpoint_url=os.environ.get("DOCUMENT_STORAGE_ENDPOINT"),
        region_name="us-east-1",
        config=Config(
            s3={"addressing_style": "path"},
            connect_timeout=3,
            read_timeout=15,
            retries={"total_max_attempts": 1},
        ),
    )


def _checksum_header(sha256: str) -> str:
    return b64encode(bytes.fromhex(sha256)).decode("ascii")


def object_is_stored(version: DocumentVersion) -> bool:
    try:
        obj = s3_client().head_object(Bucket=BUCKET, Key=version.storage_key, ChecksumMode="ENABLED")
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
            return False
        raise StorageUnavailable from error
    except BotoCoreError as error:
        raise StorageUnavailable from error

    if obj["ContentLength"] != version.size_bytes or obj.get("ChecksumSHA256") != _checksum_header(version.sha256):
        raise StorageUnavailable("Existing object differs from the reserved PDF")
    return True


def read_pdf(version: DocumentVersion) -> bytes:
    if not 0 < version.size_bytes <= MAX_PDF_BYTES:
        raise StorageUnavailable("PDF size is outside the supported limit")

    try:
        obj = s3_client().get_object(Bucket=BUCKET, Key=version.storage_key)
        with closing(obj["Body"]) as body:
            if obj.get("ContentLength") != version.size_bytes:
                raise StorageUnavailable("Stored PDF differs from the confirmed version")
            content = body.read(version.size_bytes + 1)
    except (BotoCoreError, ClientError) as error:
        raise StorageUnavailable from error

    if len(content) != version.size_bytes or sha256(content).hexdigest() != version.sha256:
        raise StorageUnavailable("Stored PDF differs from the confirmed version")
    return content


def store_pdf(version: DocumentVersion, file: BinaryIO) -> None:
    file.seek(0)
    try:
        s3_client().put_object(
            Bucket=BUCKET,
            Key=version.storage_key,
            Body=file,
            ContentType="application/pdf",
            ContentLength=version.size_bytes,
            ChecksumSHA256=_checksum_header(version.sha256),
            Metadata={"sha256": version.sha256},
            IfNoneMatch="*",
        )
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] in {409, 412} and object_is_stored(version):
            return
        raise StorageUnavailable from error
    except BotoCoreError as error:
        raise StorageUnavailable from error
