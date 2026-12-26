"""The S3 client of the evidence bucket, in AWS or at another provider (eu-hosting spec).

Outside AWS the bucket has its own endpoint and its own keys. They have their own names because
AWS_* still belong to what stays in AWS, such as SES: one process may need both.
"""

from collections.abc import Mapping
from typing import Any

import boto3  # type: ignore[import-untyped]  # boto3 ships no type stubs


def s3_client(env: Mapping[str, str]) -> Any:
    """AWS's own S3 with the ambient credentials, unless ATESTA_S3_ENDPOINT names another."""
    endpoint = env.get("ATESTA_S3_ENDPOINT")
    if endpoint is None:
        return boto3.client("s3", region_name=env.get("AWS_DEFAULT_REGION"))
    if not endpoint.startswith("https://"):
        raise ValueError("ATESTA_S3_ENDPOINT must start with https://")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=env["ATESTA_S3_REGION"],
        aws_access_key_id=env["ATESTA_S3_ACCESS_KEY_ID"],
        aws_secret_access_key=env["ATESTA_S3_SECRET_ACCESS_KEY"],
    )
