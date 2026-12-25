"""Where a customer's read-only key goes (connector-definitions spec, The credential)."""

import json
import stat
import uuid
from pathlib import Path

import boto3  # type: ignore[import-untyped]
import pytest
from atesta_api.modules.connections.credentials import (
    CredentialStoreError,
    LocalCredentialWriter,
    SecretsManagerWriter,
    credential_store_from_env,
)
from atesta_api.modules.scanning.api import LocalCredentialStore
from botocore.stub import Stubber  # type: ignore[import-untyped]

ORG = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
CONNECTION = uuid.UUID("cccccccc-0000-4000-8000-000000000001")
SECRET = {"token": "s3cret-value"}
NAME = f"atesta/atesta-dev/connector/{ORG}/{CONNECTION}"
ARN = f"arn:aws:secretsmanager:eu-south-2:123456789012:secret:{NAME}-AbC123"


@pytest.fixture(autouse=True)
def dev_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATESTA_ENV", "test")


def test_the_local_file_is_private_and_the_runner_reads_it(tmp_path: Path) -> None:
    store = LocalCredentialWriter(tmp_path)
    ref = store.put(ORG, CONNECTION, {"token": "first"})
    assert store.put(ORG, CONNECTION, SECRET) == ref == f"local:connector-{CONNECTION}"
    (path,) = tmp_path.iterdir()  # replaced whole, and no temporary file is left
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(LocalCredentialStore(tmp_path).read(ref)) == SECRET
    store.delete(ref)
    store.delete(ref)  # already gone is done
    assert list(tmp_path.iterdir()) == []


def test_the_local_store_deletes_connector_keys_only(tmp_path: Path) -> None:
    (tmp_path / "m365-scanner.json").write_text("{}")
    with pytest.raises(CredentialStoreError):
        LocalCredentialWriter(tmp_path).delete("local:m365-scanner")
    assert (tmp_path / "m365-scanner.json").exists()


def test_the_local_store_is_for_development(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ATESTA_ENV", "prod")
    with pytest.raises(RuntimeError, match="dev-only"):
        LocalCredentialWriter(tmp_path)


def secrets():  # type: ignore[no-untyped-def]
    return boto3.client(
        "secretsmanager",
        region_name="eu-south-2",
        aws_access_key_id="x",
        aws_secret_access_key="x",
    )


def test_a_key_is_created_and_then_replaced_and_never_read() -> None:
    client = secrets()
    value = json.dumps(SECRET)
    with Stubber(client) as stub:
        create = {"Name": NAME, "SecretString": value, "KmsKeyId": "key"}
        stub.add_response("create_secret", {"ARN": ARN}, create)
        stub.add_client_error("create_secret", "ResourceExistsException", expected_params=create)
        stub.add_response(
            "put_secret_value", {"ARN": ARN}, {"SecretId": NAME, "SecretString": value}
        )
        stub.add_response(
            "delete_secret", {}, {"SecretId": ARN, "ForceDeleteWithoutRecovery": True}
        )
        store = SecretsManagerWriter(client, "atesta-dev", "key")
        assert store.put(ORG, CONNECTION, SECRET) == f"aws-sm:{ARN}"
        assert store.put(ORG, CONNECTION, SECRET) == f"aws-sm:{ARN}"
        store.delete(f"aws-sm:{ARN}")
        stub.assert_no_pending_responses()


def test_a_key_whose_storing_had_no_answer_is_deleted_by_its_name() -> None:
    client = secrets()
    named = {"SecretId": NAME, "ForceDeleteWithoutRecovery": True}
    with Stubber(client) as stub:
        stub.add_response("delete_secret", {}, named)
        stub.add_client_error("delete_secret", "ResourceNotFoundException", expected_params=named)
        store = SecretsManagerWriter(client, "atesta-dev", "key")
        store.discard(ORG, CONNECTION)
        store.discard(ORG, CONNECTION)
        stub.assert_no_pending_responses()


def test_an_aws_error_says_its_code_and_never_the_key() -> None:
    client = secrets()
    with Stubber(client) as stub:
        stub.add_client_error("create_secret", "AccessDeniedException", SECRET["token"])
        with pytest.raises(CredentialStoreError) as caught:
            SecretsManagerWriter(client, "atesta-dev", "key").put(ORG, CONNECTION, SECRET)
    assert str(caught.value) == "AccessDeniedException"


@pytest.mark.parametrize(
    "ref",
    [
        "aws-sm:arn:aws:secretsmanager:eu-south-2:1:secret:atesta/atesta-dev/m365/scanner-AbC123",
        f"aws-sm:{ARN.replace('atesta-dev', 'atesta-prod')}",
        f"local:connector-{CONNECTION}",
    ],
)
def test_aws_deletes_only_this_environments_connector_keys(ref: str) -> None:
    with pytest.raises(CredentialStoreError):
        SecretsManagerWriter(secrets(), "atesta-dev", "key").delete(ref)


def test_the_environment_names_the_store(tmp_path: Path) -> None:
    assert credential_store_from_env({}) is None
    local = {"ATESTA_CREDENTIAL_STORE": "local", "ATESTA_SCAN_CREDENTIALS_DIR": str(tmp_path)}
    assert isinstance(credential_store_from_env(local), LocalCredentialWriter)
    with pytest.raises(ValueError, match="ATESTA_CREDENTIAL_STORE"):
        credential_store_from_env({"ATESTA_CREDENTIAL_STORE": "vault"})
