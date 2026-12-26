"""Which storage the evidence client talks to, and with which keys (eu-hosting spec)."""

import pytest
from atesta_api.platform.object_storage import s3_client

OTHER = {
    "ATESTA_S3_ENDPOINT": "https://s3.gra.io.cloud.ovh.net",
    "ATESTA_S3_REGION": "gra",
    "ATESTA_S3_ACCESS_KEY_ID": "storage-key",
    "ATESTA_S3_SECRET_ACCESS_KEY": "storage-secret",
}


def test_without_an_endpoint_it_is_aws_in_its_region() -> None:
    client = s3_client({"AWS_DEFAULT_REGION": "eu-south-2"})
    assert client.meta.endpoint_url == "https://s3.eu-south-2.amazonaws.com"


def test_another_provider_gets_its_own_keys_and_never_the_aws_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "mail-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "mail-secret")  # nosec - never sent
    client = s3_client(OTHER)
    assert client.meta.endpoint_url == OTHER["ATESTA_S3_ENDPOINT"]
    signed = client.generate_presigned_url("get_object", Params={"Bucket": "b", "Key": "k"})
    assert "storage-key" in signed and "mail-key" not in signed


@pytest.mark.parametrize("missing", sorted(set(OTHER) - {"ATESTA_S3_ENDPOINT"}))
def test_a_missing_key_stops_the_start(missing: str) -> None:
    with pytest.raises(KeyError, match=missing):
        s3_client({k: v for k, v in OTHER.items() if k != missing})


def test_never_in_clear() -> None:
    with pytest.raises(ValueError, match="https"):
        s3_client({**OTHER, "ATESTA_S3_ENDPOINT": "http://s3.gra.io.cloud.ovh.net"})
