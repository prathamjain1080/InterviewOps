import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

import boto3
from botocore.exceptions import ClientError

from .config import settings


def client():
    c = settings()
    return boto3.client(
        "s3",
        endpoint_url=c.s3_endpoint,
        aws_access_key_id=c.s3_access_key,
        aws_secret_access_key=c.s3_secret_key,
        region_name="us-east-1",
    )


def put(key, content, content_type="application/octet-stream"):
    if settings().storage_backend == "local":
        path = Path(settings().data_dir) / "objects" / key
        path.parent.mkdir(parents=True, exist_ok=True)
        # Readers see either the previous complete object or the new complete object.
        with NamedTemporaryFile(dir=path.parent, prefix=".upload-", delete=False) as temp:
            temp_path = Path(temp.name)
            try:
                temp.write(content)
                temp.flush()
                os.replace(temp_path, path)
            finally:
                temp_path.unlink(missing_ok=True)
    else:
        client().put_object(Bucket=settings().s3_bucket, Key=key, Body=content, ContentType=content_type)


def get(key):
    if settings().storage_backend == "local":
        return (Path(settings().data_dir) / "objects" / key).read_bytes()
    return client().get_object(Bucket=settings().s3_bucket, Key=key)["Body"].read()


def get_optional(key):
    """Only a genuinely missing object is a cache miss; storage errors must propagate."""
    try:
        return get(key)
    except FileNotFoundError:
        return None
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "NotFound", "404"):
            return None
        raise


def delete(key):
    if settings().storage_backend == "local":
        (Path(settings().data_dir) / "objects" / key).unlink(missing_ok=True)
    else:
        client().delete_object(Bucket=settings().s3_bucket, Key=key)


def cleanup_audio():
    """Expire recordings after 24 hours and cached question speech after seven days."""
    current = datetime.now(UTC)
    for prefix, cutoff in (("audio", current - timedelta(hours=24)), ("speech", current - timedelta(days=7))):
        _cleanup_prefix(prefix, cutoff)


def _cleanup_prefix(prefix, cutoff):
    if settings().storage_backend == "local":
        for path in (Path(settings().data_dir) / "objects" / prefix).glob("**/*"):
            if path.is_file() and datetime.fromtimestamp(path.stat().st_mtime, UTC) < cutoff:
                path.unlink()
    else:
        for page in (
            client()
            .get_paginator("list_objects_v2")
            .paginate(Bucket=settings().s3_bucket, Prefix=prefix + "/")
        ):
            for obj in page.get("Contents", []):
                if obj["LastModified"] < cutoff:
                    delete(obj["Key"])
