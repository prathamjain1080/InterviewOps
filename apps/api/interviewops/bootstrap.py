"""Infrastructure initialization; no tokens or model calls."""

import time
from botocore.exceptions import ClientError, EndpointConnectionError
from .config import settings
from .storage import client
from .workflows import durable_graph


def main():
    if settings().storage_backend == "s3":
        for attempt in range(20):
            try:
                s3 = client()
                try:
                    s3.head_bucket(Bucket=settings().s3_bucket)
                except ClientError as exc:
                    if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                        raise
                    s3.create_bucket(Bucket=settings().s3_bucket)
                break
            except EndpointConnectionError:
                if attempt == 19:
                    raise
                time.sleep(1)
    with durable_graph():
        pass


if __name__ == "__main__":
    main()
